"""通用 SVG 动画播放器 —— 一个播放器，两种场景，消费同一种事件序列。

设计要点：
- 纯 SVG + 原生 JS，零外部依赖，可离线运行。
- "状态重建"式播放：任意时刻 t 都从初始状态按序重放所有事件并插值，
  因此天然支持暂停、拖动进度条、变速。
- 动作事件的时间戳 = 动作完成时刻（与引擎一致），插值区间为 [t - duration, t]。
- 晶圆位置、机械手角度全部由事件驱动 —— 动画是算法结果的"投影"，不是表演。

两种场景：
- fab_tour : 芯片全流程导览（工位横排，晶圆点移动）
- machine  : 镀膜机俯视图（中央双臂机械手，腔体环绕）

机械手建模：两臂从中心向同一方向伸出、并排相差一小角度（对标真实双臂 swap 机械手）。
swap 动画 = 旧片从腔滑入一臂、新片从另一臂滑入腔，机械手不转位 —— 体现"一次到位"。
"""

from __future__ import annotations

import json
from typing import Any

# 与 IDE 浅色主题一致的调色板
C = {
    "INK": "#2C2C2A",
    "MUTED": "#5F5E5A",
    "LINE": "#D3D1C7",
    "BG": "#FFFFFF",
    "PANEL": "#F1EFE8",
    "TEAL": "#0F6E56",
    "TEAL_FILL": "#E1F5EE",
    "AMBER": "#BA7517",
    "AMBER_FILL": "#FAEEDA",
    "GREEN": "#3B6D11",
    "GREEN_FILL": "#EAF3DE",
    "RED": "#A32D2D",
    "BLUE": "#185FA5",
    "BLUE_FILL": "#E6F1FB",
}

_JS = r"""
(function(){
  const scene = __SCENE__;
  const events = __EVENTS__;
  const SCALE = __SCALE__;   // 事件时间单位 -> 动画秒
  const kind = scene.kind;
  // 机器场景用更紧凑的画布：并排两列时仍能看清文字
  const W = (kind === 'machine') ? 470 : 680, H = (kind === 'machine') ? 322 : 250;
  const svg = document.getElementById('wf-svg');
  const cap = document.getElementById('wf-cap');
  const btnPlay = document.getElementById('wf-play');
  const btnReset = document.getElementById('wf-reset');
  const speedSel = document.getElementById('wf-speed');
  const scrub = document.getElementById('wf-scrub');
  const clock = document.getElementById('wf-clock');
  const NS = 'http://www.w3.org/2000/svg';
  const TAU = Math.PI*2;

  function el(tag, attrs, parent){
    const e = document.createElementNS(NS, tag);
    for (const k in attrs) e.setAttribute(k, attrs[k]);
    (parent || svg).appendChild(e);
    return e;
  }
  function txt(x, y, s, attrs, parent){
    const t = el('text', Object.assign({x:x, y:y, 'font-family':'inherit', 'font-size':12, fill:__C_INK__}, attrs||{}), parent);
    t.textContent = s;
    return t;
  }
  const lerp = (a,b,p) => a + (b-a)*p;
  const ease = p => p < 0.5 ? 2*p*p : 1 - Math.pow(-2*p+2, 2)/2;
  const clamp01 = v => Math.min(1, Math.max(0, v));

  // ---------------- 布局 ----------------
  const nodes = {};
  const waferIds = scene.waferIds || ['W'];
  const center = (kind === 'machine') ? {x:205, y:162} : {x:340, y:150};
  const R = 100, ARM_R = 54, ARM_SEP = 0.42, CH_R = 34, CH_IN = 25;  // ARM_SEP: 两臂夹角(rad)
  const CH_CIRC = 2 * Math.PI * CH_R;

  if (kind === 'machine'){
    nodes['loadlock'] = {x:center.x - 140, y:center.y, angle:Math.PI, kind:'loadlock', label:'晶圆出入口'};
    const n = scene.chambers.length;
    scene.chambers.forEach((cid, i)=>{
      const a = (n === 1) ? 0 : (-68 + 136 * i / (n - 1)) * Math.PI / 180;
      nodes[cid] = {x:center.x + R*Math.cos(a), y:center.y + R*Math.sin(a), angle:a, kind:'chamber', label:'腔' + cid.split(':')[1]};
    });
  } else {
    const sts = scene.nodes || scene.stations || [];
    const n = sts.length, w = 112, gap = 18, h = 70;
    const x0 = (W - (n*w + (n-1)*gap)) / 2 + w/2;
    sts.forEach((s,i)=>{ nodes[s.id] = {x:x0 + i*(w+gap), y:118, w:w, h:h, kind:'station', label:s.label, sub:s.sublabel, role:s.role, focus:s.focus}; });
  }

  // ---------------- 机械手（静态绘制需要引用，故先声明） ----------------
  const robot = {angle:Math.PI, from:Math.PI, to:Math.PI, holding:[null,null], waiting:false, idle:false};

  // ---------------- 静态绘制 ----------------
  svg.setAttribute('viewBox', '0 0 ' + W + ' ' + H);
  svg.setAttribute('preserveAspectRatio', 'xMidYMid meet');
  svg.setAttribute('width', '100%');
  el('rect', {x:0,y:0,width:W,height:H,fill:__C_BG__,rx:12});
  const gEdges = el('g', {}), gNodes = el('g', {}), gRobot = el('g', {}), gWafers = el('g', {}), gOverlay = el('g', {});

  if (kind === 'machine'){
    el('circle', {cx:center.x, cy:center.y, r:R, fill:'none', stroke:__C_LINE__, 'stroke-width':0.8, 'stroke-dasharray':'4 4'}, gEdges);
    for (const id in nodes){ const nd = nodes[id]; el('line', {x1:center.x, y1:center.y, x2:nd.x, y2:nd.y, stroke:__C_LINE__, 'stroke-width':0.8}, gEdges); }
    txt(14, 20, '已完成', {fill:__C_MUTED__, 'font-weight':500}, gOverlay);
    for (const cid of scene.chambers){
      const nd = nodes[cid]; const g = el('g', {}, gNodes); nd.g = g;
      nd.ring = el('circle', {cx:nd.x, cy:nd.y, r:CH_R, fill:__C_PANEL__, stroke:__C_LINE__, 'stroke-width':1}, g);
      nd.progress = el('circle', {cx:nd.x, cy:nd.y, r:CH_R, fill:'none', stroke:__C_AMBER__, 'stroke-width':4, 'stroke-dasharray':'0 ' + CH_CIRC, transform:'rotate(-90 '+nd.x+' '+nd.y+')', 'stroke-linecap':'round', opacity:0}, g);
      el('circle', {cx:nd.x, cy:nd.y, r:CH_IN, fill:__C_BG__, stroke:__C_LINE__, 'stroke-width':0.8}, g);
      txt(nd.x, nd.y - CH_R - 9, nd.label, {'text-anchor':'middle', 'font-weight':500}, g);
      nd.status = txt(nd.x, nd.y + CH_R + 14, '空闲', {'text-anchor':'middle', fill:__C_MUTED__}, g);
    }
    const ll = nodes['loadlock']; ll.g = el('g', {}, gNodes);
    ll.box = el('rect', {x:ll.x-36, y:ll.y-50, width:72, height:100, rx:10, fill:__C_BLUE_FILL__, stroke:__C_BLUE__, 'stroke-width':1}, ll.g);
    txt(ll.x, ll.y - 58, '晶圆出入口', {'text-anchor':'middle', 'font-weight':500, fill:__C_BLUE__}, ll.g);
    ll.status = txt(ll.x, ll.y + 66, '', {'text-anchor':'middle', fill:__C_MUTED__}, ll.g);
    robot.base = el('circle', {cx:center.x, cy:center.y, r:9, fill:__C_TEAL__}, gRobot);
    robot.arm0 = el('line', {stroke:__C_TEAL__, 'stroke-width':5, 'stroke-linecap':'round'}, gRobot);
    robot.arm1 = el('line', {stroke:__C_TEAL__, 'stroke-width':5, 'stroke-linecap':'round', 'stroke-dasharray':'3 3'}, gRobot);
    robot.label = txt(center.x, center.y + 24, '机械手', {'text-anchor':'middle', fill:__C_MUTED__}, gRobot);
  } else {
    for (const id in nodes){
      const nd = nodes[id]; const g = el('g', {}, gNodes); nd.g = g;
      nd.box = el('rect', {x:nd.x-nd.w/2, y:nd.y-nd.h/2, width:nd.w, height:nd.h, rx:10, fill:__C_PANEL__, stroke:__C_LINE__, 'stroke-width':1}, g);
      txt(nd.x, nd.y - 5, nd.label, {'text-anchor':'middle', 'font-weight':500}, g);
      txt(nd.x, nd.y + 15, nd.sub, {'text-anchor':'middle', 'font-size':10, fill:__C_MUTED__}, g);
      txt(nd.x, nd.y + nd.h/2 + 16, nd.role==='back' ? '后道' : (nd.role==='start' ? '起点' : '前道 · 循环'), {'text-anchor':'middle', 'font-size':10, fill:nd.role==='front'?__C_AMBER__:__C_MUTED__}, g);
    }
    const dep = nodes['dep'], etch = nodes['etch'];
    if (dep && etch){
      el('path', {d:'M '+etch.x+' '+(etch.y+etch.h/2)+' C '+etch.x+' '+(etch.y+100)+', '+dep.x+' '+(dep.y+100)+', '+dep.x+' '+(dep.y+dep.h/2), fill:'none', stroke:__C_AMBER__, 'stroke-width':1, 'stroke-dasharray':'3 3'}, gEdges);
      txt((dep.x+etch.x)/2, dep.y + 84, '铺膜 → 光刻 → 刻蚀，循环 × 几百轮', {'text-anchor':'middle', 'font-size':10, fill:__C_AMBER__}, gEdges);
    }
  }

  // ---------------- 晶圆 ----------------
  const wafers = {};
  waferIds.forEach(id=>{
    const w = {id:id, g: el('g', {}, gWafers), loc:null, x:0, y:0, visible:true, done:false};
    w.circle = el('circle', {cx:0, cy:0, r:9, fill:__C_BG__, stroke:__C_INK__, 'stroke-width':1.2}, w.g);
    txt(0, 0.5, id, {'font-size':10, 'text-anchor':'middle', 'dominant-baseline':'central', 'font-weight':500, fill:__C_INK__}, w.g);
    wafers[id] = w;
  });

  function armPos(i){
    const a = robot.angle + (i === 0 ? -ARM_SEP/2 : ARM_SEP/2);
    return {x:center.x + ARM_R*Math.cos(a), y:center.y + ARM_R*Math.sin(a)};
  }
  function nodePos(id){ const nd = nodes[id]; return nd ? {x:nd.x, y:nd.y} : {x:center.x, y:center.y}; }

  let capText = '';
  let doneOrder = [];

  function resetState(){
    robot.angle = Math.PI; robot.from = Math.PI; robot.to = Math.PI; robot.holding = [null,null]; robot.waiting = false; robot.idle = false;
    for (const id in nodes){ const nd = nodes[id]; nd.hl = false; nd.dim = false; nd.state = 'idle'; nd.prog = 0; }
    for (const id in wafers){ const w = wafers[id]; w.loc = (kind === 'machine') ? 'loadlock' : null; w.visible = (kind === 'machine'); w.done = false; }
    capText = '';
  }

  function evDur(e){ return (e.detail && e.detail.duration) ? e.detail.duration * SCALE : 0; }
  function phase(e, cur){ const d = evDur(e); return d > 0 ? clamp01((cur - (e.t*SCALE - d)) / d) : (cur >= e.t*SCALE ? 1 : 0); }

  function applyEvent(e, cur){
    const d = e.detail || {};
    const p = phase(e, cur), q = ease(p);
    const started = cur >= e.t*SCALE - evDur(e);
    if (!started) return;
    switch (e.kind){
      case 'narrate': capText = e.caption; break;
      case 'appear': { const w = wafers[waferIds[0]], nd = nodes[d.at]; if (w && nd){ w.visible = true; w.x = nd.x; w.y = nd.y - nd.h/2 - 14; w.loc = d.at; } capText = e.caption; break; }
      case 'wafer_move': { const w = wafers[waferIds[0]], a = nodes[e.src], b = nodes[e.dst]; if (w && a && b){ w.visible = true; w.x = lerp(a.x, b.x, q); w.y = lerp(a.y, b.y, q) - a.h/2 - 14 - Math.sin(q*Math.PI)*10; w.loc = e.dst; } capText = e.caption; break; }
      case 'highlight': if (nodes[d.target]) nodes[d.target].hl = true; capText = e.caption; break;
      case 'dim_others': for (const id in nodes) nodes[id].dim = (id !== d.keep); capText = e.caption; break;
      case 'focus': for (const id in nodes){ nodes[id].dim = (id !== d.target); nodes[id].hl = (id === d.target); } capText = e.caption; break;
      case 'robot_move': { const a = nodes[e.src], b = nodes[e.dst]; if (a && b){ let diff = b.angle - a.angle; while (diff > Math.PI) diff -= TAU; while (diff < -Math.PI) diff += TAU; robot.angle = a.angle + diff*q; } capText = e.caption; break; }
      case 'pick': { const w = wafers[e.wafer]; if (w){ const a = nodePos(e.src), b = armPos(e.arm); w.x = lerp(a.x, b.x, q); w.y = lerp(a.y, b.y, q); if (p >= 1){ w.loc = 'arm'+e.arm; robot.holding[e.arm] = e.wafer; if (nodes[e.src].kind === 'chamber') nodes[e.src].state = 'idle'; } } capText = e.caption; break; }
      case 'place': { const w = wafers[e.wafer]; if (w){ const a = armPos(e.arm), b = nodePos(e.dst); w.x = lerp(a.x, b.x, q); w.y = lerp(a.y, b.y, q); if (p >= 1){ robot.holding[e.arm] = null; w.loc = e.dst; if (e.dst === 'loadlock'){ w.done = true; if (!doneOrder.includes(e.wafer)) doneOrder.push(e.wafer); w.loc = 'done'; } } } capText = e.caption; break; }
      case 'swap': { const wIn = wafers[e.wafer], wOut = wafers[d.wafer_out], c = nodePos(e.src), aNew = armPos(e.arm), aOld = armPos(1-e.arm);
        if (p < 0.5){ const r = ease(p*2); if (wOut){ wOut.x = lerp(c.x, aOld.x, r); wOut.y = lerp(c.y, aOld.y, r); } if (wIn){ wIn.x = aNew.x; wIn.y = aNew.y; } }
        else { const r = ease((p-0.5)*2); if (wOut){ wOut.x = aOld.x; wOut.y = aOld.y; } if (wIn){ wIn.x = lerp(aNew.x, c.x, r); wIn.y = lerp(aNew.y, c.y, r); } }
        if (p >= 1){ robot.holding[e.arm] = null; robot.holding[1-e.arm] = d.wafer_out; if (wIn) wIn.loc = e.src; if (wOut) wOut.loc = 'arm'+(1-e.arm); if (nodes[e.src]) nodes[e.src].state = 'idle'; }
        capText = e.caption; break; }
      case 'process_end': { const nd = nodes[e.actor]; if (nd) nd.state = 'done'; capText = e.caption; break; }
      case 'wait': robot.waiting = (p < 1); capText = e.caption; break;
      case 'idle': robot.idle = (p < 1); capText = e.caption; break;
      case 'done': capText = e.caption; break;
    }
  }

  function apply(cur){
    resetState(); doneOrder = [];
    // 先固定已完成顺序（place→loadlock 完成的事件）
    events.forEach(e => { if (e.kind === 'place' && e.dst === 'loadlock' && cur >= e.t*SCALE && !doneOrder.includes(e.wafer)) doneOrder.push(e.wafer); });
    events.forEach(e => applyEvent(e, cur));
    // 腔体工艺进度（独立于事件状态机，直接按 start/end 配对计算）
    if (kind === 'machine'){
      for (const cid of scene.chambers){
        const nd = nodes[cid]; let st = null;
        events.forEach(e => { if (e.kind === 'process_start' && e.actor === cid && e.t*SCALE <= cur) st = e; });
        if (st){
          const en = events.find(e => e.kind === 'process_end' && e.actor === cid && e.wafer === st.wafer);
          const s = st.t*SCALE, f = en ? en.t*SCALE : s;
          if (cur < f){ nd.state = 'processing'; nd.prog = (cur - s)/(f - s); }
          else if (nd.state !== 'idle'){ nd.state = 'done'; nd.prog = 1; }
          else nd.prog = 0;
        }
      }
    }
    render();
  }

  function render(){
    for (const id in nodes){
      const nd = nodes[id]; if (!nd.g) continue;
      nd.g.setAttribute('opacity', nd.dim ? 0.3 : 1);
      if (nd.kind === 'chamber'){
        let fill = __C_PANEL__, stroke = __C_LINE__, st = '空闲', col = __C_MUTED__;
        if (nd.state === 'processing'){ fill = __C_AMBER_FILL__; stroke = __C_AMBER__; st = '镀膜中'; col = __C_AMBER__; }
        else if (nd.state === 'done'){ fill = __C_GREEN_FILL__; stroke = __C_GREEN__; st = '完成 · 等取'; col = __C_GREEN__; }
        else if (nd.hl){ stroke = __C_TEAL__; }
        nd.ring.setAttribute('fill', fill); nd.ring.setAttribute('stroke', stroke); nd.ring.setAttribute('stroke-width', nd.hl ? 2.5 : 1);
        nd.progress.setAttribute('opacity', nd.state === 'processing' ? 1 : 0);
        nd.progress.setAttribute('stroke-dasharray', (CH_CIRC*(nd.prog||0)) + ' ' + CH_CIRC);
        nd.status.textContent = st; nd.status.setAttribute('fill', col);
      } else if (nd.kind === 'station'){
        const isFocus = nd.focus;
        nd.box.setAttribute('fill', nd.hl ? (isFocus ? __C_TEAL_FILL__ : __C_AMBER_FILL__) : __C_PANEL__);
        nd.box.setAttribute('stroke', nd.hl ? (isFocus ? __C_TEAL__ : __C_AMBER__) : (isFocus ? __C_TEAL__ : __C_LINE__));
        nd.box.setAttribute('stroke-width', nd.hl ? 2.5 : (isFocus ? 1.5 : 1));
      } else if (nd.kind === 'loadlock'){
        const waiting = waferIds.filter(w => wafers[w].loc === 'loadlock' && !wafers[w].done).length;
        nd.status.textContent = waiting ? ('待处理 ' + waiting + ' 片') : '料已发完';
      }
    }
    if (kind === 'machine'){
      const a0 = armPos(0), a1 = armPos(1);
      robot.arm0.setAttribute('x1', center.x); robot.arm0.setAttribute('y1', center.y); robot.arm0.setAttribute('x2', a0.x); robot.arm0.setAttribute('y2', a0.y);
      robot.arm1.setAttribute('x1', center.x); robot.arm1.setAttribute('y1', center.y); robot.arm1.setAttribute('x2', a1.x); robot.arm1.setAttribute('y2', a1.y);
      const col = robot.idle ? __C_RED__ : (robot.waiting ? __C_AMBER__ : __C_TEAL__);
      robot.arm0.setAttribute('stroke', col); robot.arm1.setAttribute('stroke', col); robot.base.setAttribute('fill', col);
      robot.label.textContent = robot.idle ? '机械手 · 空等（浪费）' : (robot.waiting ? '机械手 · 提前到位守着' : '机械手');
      robot.label.setAttribute('fill', col);
    }
    for (const id in wafers){
      const w = wafers[id]; let x = w.x, y = w.y, vis = w.visible;
      if (kind === 'machine'){
        vis = true;
        if (w.loc === 'loadlock'){ const idx = waferIds.filter(k => wafers[k].loc === 'loadlock').indexOf(id); x = nodes.loadlock.x; y = nodes.loadlock.y - 34 + idx*(68/Math.max(1, waferIds.length-1)); }
        else if (w.loc === 'done'){ const idx = doneOrder.indexOf(id); x = 22 + (idx%6)*18; y = 38 + Math.floor(idx/6)*18; }
        else if (w.loc === 'arm0' || w.loc === 'arm1'){ const p = armPos(parseInt(w.loc[3])); x = p.x; y = p.y; }
        else if (w.loc && nodes[w.loc]){ x = nodes[w.loc].x; y = nodes[w.loc].y; }
      }
      if (!vis){ w.g.setAttribute('display', 'none'); continue; }
      w.g.removeAttribute('display');
      w.g.setAttribute('transform', 'translate(' + x + ' ' + y + ')');
      w.circle.setAttribute('fill', w.done ? __C_GREEN_FILL__ : __C_BG__); w.circle.setAttribute('stroke', w.done ? __C_GREEN__ : __C_INK__);
    }
    cap.textContent = capText;
  }

  // ---------------- 播放控制 ----------------
  // total 是本面板自己的总时长：两侧 makespan 可能不同（如 42 vs 29），
  // 所以联动只传"重播/倍速"信号，绝不传进度百分比或绝对时间。
  const total = Math.max(...events.map(e => e.t), 0.1) * SCALE;
  const st = {t:0, playing:true, last:null};
  function loop(ts){
    if (st.playing){
      if (st.last == null) st.last = ts;
      st.t += (ts - st.last)/1000 * parseFloat(speedSel.value); st.last = ts;
      if (st.t >= total){ st.t = total; st.playing = false; }
      apply(st.t); updateUI();
    }
    requestAnimationFrame(loop);
  }
  function updateUI(){
    btnPlay.textContent = st.playing ? '暂停' : '播放';
    scrub.value = Math.round(st.t / total * 1000);
    const shown = st.t / SCALE;
    clock.textContent = (kind === 'machine' ? 't = ' + shown.toFixed(1) + ' / ' + (total/SCALE).toFixed(1) : shown.toFixed(1) + 's / ' + (total/SCALE).toFixed(0) + 's');
  }
  function replay(){ st.t = 0; st.playing = true; st.last = null; apply(0); updateUI(); }
  function setSpeed(v){ speedSel.value = v; }  // 只改倍速，不动时间轴

  // 两个机器面板是各自独立的 iframe，靠一条"本页专属"的广播通道联动。
  // 通道名挂在父页面：同一页的两个面板拿到同一个名字而互通，不同标签页互不串扰。
  // BroadcastChannel 不把消息回传给自己，所以本地动作要显式执行，再通知对方。
  let bus = null;
  if (kind === 'machine'){
    try {
      const win = window.parent;
      let name = win.__wfMachineChannel;
      if (!name){
        name = 'wf-machine-' + Math.random().toString(36).slice(2);
        win.__wfMachineChannel = name;
      }
      bus = new BroadcastChannel(name);
      bus.onmessage = (ev) => {
        const msg = ev.data;
        if (!msg) return;
        if (msg.type === 'replay') replay();
        else if (msg.type === 'speed') setSpeed(msg.value);
      };
    } catch (e) { bus = null; }  // 极端跨域环境：退回各自独立播放
  }
  function announce(type, value){
    if (bus) bus.postMessage(value === undefined ? {type:type} : {type:type, value:value});
  }

  btnPlay.onclick = ()=>{ st.playing = !st.playing; st.last = null; updateUI(); };
  btnReset.onclick = ()=>{ replay(); announce('replay'); };
  scrub.oninput = ()=>{ st.t = scrub.value/1000 * total; st.playing = false; apply(st.t); updateUI(); };
  speedSel.onchange = ()=>{ announce('speed', speedSel.value); };
  apply(0); updateUI();
  requestAnimationFrame(loop);
})();
"""

_HTML = r"""
<!DOCTYPE html><html><head><meta charset="utf-8"><style>
body{margin:0;font-family:-apple-system,BlinkMacSystemFont,"SF Pro Display","PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif;color:__C_INK__;background:transparent;-webkit-font-smoothing:antialiased}
.wf{width:100%;margin:0 auto}
/* 舞台固定高度：SVG 按 viewBox 等比缩放并居中，左右两列播放器严格等高，控件不会被裁 */
.wf-stage{height:__STAGE_H__px;width:100%;display:flex;align-items:center;justify-content:center}
#wf-svg{display:block;width:100%;height:100%}
.wf-cap{height:52px;box-sizing:border-box;margin-top:8px;padding:8px 12px;border-radius:8px;background:__C_PANEL__;font-size:12.5px;line-height:1.6;overflow:hidden}
.wf-cap b{color:__C_TEAL__;font-weight:600;margin-right:8px;font-size:11px;letter-spacing:.04em}
#wf-cap{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.wf-ctl{display:grid;grid-template-columns:auto auto auto minmax(90px,1fr) auto;align-items:center;gap:9px;margin-top:9px}
.wf-ctl button{border:1px solid __C_LINE__;background:__C_BG__;color:__C_INK__;border-radius:7px;padding:5px 0;font-family:inherit;font-size:12px;cursor:pointer;min-width:50px;text-align:center}
.wf-ctl button:hover{border-color:__C_TEAL__;color:__C_TEAL__}
.wf-ctl select{border:1px solid __C_LINE__;border-radius:7px;padding:4px 6px;font-family:inherit;font-size:12px;background:__C_BG__;color:__C_INK__}
.wf-ctl input[type=range]{width:100%;min-width:90px;accent-color:__C_TEAL__}
.wf-clock{font-size:12px;color:__C_MUTED__;font-variant-numeric:tabular-nums;min-width:112px;text-align:right;white-space:nowrap}
</style></head><body><div class="wf">
<div class="wf-stage">
<svg id="wf-svg" xmlns="http://www.w3.org/2000/svg"></svg>
</div>
<div class="wf-cap"><b>旁白</b><span id="wf-cap"></span></div>
<div class="wf-ctl">
  <button id="wf-play">暂停</button><button id="wf-reset">重播</button>
  <select id="wf-speed"><option value="0.5">0.5×</option><option value="1" selected>1×</option><option value="2">2×</option><option value="4">4×</option></select>
  <input id="wf-scrub" type="range" min="0" max="1000" value="0">
  <span id="wf-clock" class="wf-clock"></span>
</div></div></body></html>
"""


def _sub(template: str, quote: bool = False) -> str:
    """替换颜色占位符。quote=True 用于 JS（值需是字符串字面量），False 用于 HTML/CSS。"""
    for k, v in C.items():
        template = template.replace(f"__C_{k}__", f'"{v}"' if quote else v)
    return template


def machine_scene(chamber_ids: list[str], wafer_ids: list[str]) -> dict[str, Any]:
    """构造镀膜机场景描述，供播放器渲染。"""
    return {"kind": "machine", "chambers": list(chamber_ids), "waferIds": list(wafer_ids)}


# 舞台高度：SVG 等比缩放居中，不随列宽拉伸；iframe 高度由它推导，避免控件被裁。
STAGE_HEIGHT = {"machine": 330, "fab_tour": 300}


def player_html(
    scene: dict[str, Any],
    events: list[dict[str, Any]],
    *,
    time_scale: float = 1.0,
    stage_height: int | None = None,
    font_stack: str | None = None,
) -> str:
    """生成一段自包含的播放器 HTML，可放进 iframe 或写进静态页面。

    事件在生成时就序列化进脚本，因此产物不依赖 Streamlit，也不依赖任何
    外部资源：静态站点在浏览器里跑完仿真后，用同一个函数拼播放器。
    机器场景的两个播放器会在运行时通过 BroadcastChannel 联动重播与倍速；
    通道名在浏览器里按父页面生成，与这里产生的 HTML 字节无关。
    """
    kind = scene.get("kind", "fab_tour")
    if stage_height is None:
        stage_height = STAGE_HEIGHT.get(kind, 300)

    js = _sub(_JS, quote=True)
    js = js.replace("__SCENE__", json.dumps(scene, ensure_ascii=False))
    js = js.replace("__EVENTS__", json.dumps(events, ensure_ascii=False))
    js = js.replace("__SCALE__", repr(float(time_scale)))
    html = _sub(_HTML).replace("__STAGE_H__", str(stage_height))
    if font_stack:
        # iframe 是独立文档，需自带字体栈；LXGW 的 @import 由外层页面已加载的字体缓存命中。
        lxgw = '"LXGW WenKai"' in font_stack
        imp = "@import url('https://cdnjs.cloudflare.com/ajax/libs/lxgw-wenkai-webfont/1.6.0/style.min.css');" if lxgw else ""
        html = html.replace("<style>", f"<style>{imp}", 1)
        html = html.replace(
            'font-family:-apple-system,BlinkMacSystemFont,"SF Pro Display","PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif',
            f"font-family:{font_stack}",
        )
    # 模板首尾的换行只是为了源码好读；产物要嵌进 iframe，去掉。
    return html.replace("</body>", f"<script>{js}</script></body>").strip()


def render(
    scene: dict[str, Any],
    events: list[dict[str, Any]],
    *,
    time_scale: float = 1.0,
    height: int | None = None,
    stage_height: int | None = None,
    font_stack: str | None = None,
) -> None:
    """在 Streamlit 中渲染动画播放器。

    time_scale: 事件时间单位 -> 动画秒。仿真场景传 0.55 左右；导览脚本本身以秒计，传 1.0。
    stage_height: SVG 舞台像素高度；不传则按场景取默认值。
    """
    import streamlit as st

    if stage_height is None:
        stage_height = STAGE_HEIGHT.get(scene.get("kind", "fab_tour"), 300)
    if height is None:
        height = stage_height + 120  # 舞台 + 固定高度旁白 + 控件 + 间距
    html = player_html(
        scene,
        events,
        time_scale=time_scale,
        stage_height=stage_height,
        font_stack=font_stack,
    )
    # st.iframe 接受 HTML 字符串并按 srcdoc 内嵌；components.v1.html 已被弃用。
    st.iframe(html, height=height)
