"""界面视觉规范 —— 浅色、克制，靠排版和留白取胜，不靠装饰。

所有页面共用一个色板和一套间距规则；第二层的左右面板通过这里的
固定高度组件保证像素级对齐。CSS 只作用于本应用自己的类名和
Streamlit 的语义容器，不碰组件内部布局。
"""

from __future__ import annotations

import html

import streamlit as st

# 与 animator.C 保持同一套色板（浅色主题）
INK = "#2C2C2A"
MUTED = "#6B6963"
FAINT = "#9A978E"
LINE = "#E4E2DA"
BG = "#FCFBF8"
PANEL = "#F6F4EE"
TEAL = "#0F6E56"
TEAL_FILL = "#E6F4EF"
AMBER = "#A96913"

# 固定用霞鹜文楷（楷体书写感），后接系统字体栈：CDN 不可达或离线时自动回退，不影响功能。
# cdnjs 国内可直连；CSS 按 unicode-range 分片，浏览器只下载页面实际用到的字形。
FONT_SYSTEM = '-apple-system,BlinkMacSystemFont,"SF Pro Display","PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif'
FONT_LXGW = '"LXGW WenKai",' + FONT_SYSTEM
LXGW_IMPORT = "@import url('https://cdnjs.cloudflare.com/ajax/libs/lxgw-wenkai-webfont/1.6.0/style.min.css');"

GLOBAL_CSS = """
<style>
__WF_IMPORT__
:root{
  --wf-ink:#2C2C2A; --wf-muted:#6B6963; --wf-faint:#9A978E;
  --wf-line:#E4E2DA; --wf-bg:#FCFBF8; --wf-panel:#F6F4EE;
  --wf-accent:#0F6E56; --wf-amber:#A96913;
  --wf-font:__WF_FONT__;
}
/* Streamlit 默认给标题/正文/caption 套 Source Sans（无中文字形，中文会掉到不统一的回退字体）。
   这里只覆盖文字容器，不碰按钮里的图标字形。 */
.wf-hero,.wf-hero *,h1,h2,h3,h4,
[data-testid="stCaptionContainer"],[data-testid="stCaptionContainer"] *,
[data-testid="stMarkdownContainer"],[data-testid="stMarkdownContainer"] *,
[data-testid="stMetricLabel"],[data-testid="stMetricValue"],[data-testid="stMetricDelta"],
[data-testid="stDataFrame"],[data-testid="stDataFrame"] *,
[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] *,
[data-testid="stSidebar"] [data-testid="stCaptionContainer"] *{
  font-family:var(--wf-font) !important;
}
[data-testid="stAppViewContainer"]{background:var(--wf-bg)}
[data-testid="stSidebar"]{background:#F8F7F3;border-right:1px solid var(--wf-line)}
[data-testid="stSidebar"] [data-testid="stSidebarContent"]{padding-top:1.6rem}
[data-testid="stSidebar"] h2{font-size:.95rem;font-weight:600;letter-spacing:.02em;margin:0 0 .2rem}
[data-testid="stSidebar"] small{font-size:.74rem;color:var(--wf-muted)}
[data-testid="stSidebar"] [data-testid="stSlider"]{margin-bottom:.2rem}
[data-testid="stSidebar"] [data-testid="stNumberInput"]{margin-bottom:.2rem}

.main .block-container{max-width:1480px;padding-top:1.8rem;padding-bottom:3rem;margin:0 auto}
html,body,[class*=" css"]{font-family:var(--wf-font);color:var(--wf-ink);
  -webkit-font-smoothing:antialiased;-moz-osx-font-smoothing:grayscale}
h1{font-size:1.85rem;line-height:1.25;font-weight:600;letter-spacing:-.01em;margin:0}
h2{font-size:1.12rem;line-height:1.4;font-weight:600;letter-spacing:0;margin:.2rem 0 .45rem}
h3{font-size:.98rem;line-height:1.45;font-weight:600;margin:.2rem 0 .35rem}
[data-testid="stCaptionContainer"],.stCaption{color:var(--wf-muted);font-size:.83rem;line-height:1.65}
[data-testid="stCaptionContainer"] p{margin:0}

[data-testid="stTabs"] [role="tablist"]{gap:2.2rem;border-bottom:1px solid var(--wf-line);margin:.9rem 0 1.1rem}
[data-testid="stTabs"] [role="tab"]{
  padding:.55rem .05rem .65rem;background:none;border:none;border-bottom:2px solid transparent;
  color:var(--wf-muted);font-size:.92rem;font-weight:500;letter-spacing:.01em;
}
[data-testid="stTabs"] [role="tab"]:hover{color:var(--wf-ink)}
[data-testid="stTabs"] [role="tab"][aria-selected="true"]{
  color:var(--wf-accent);border-bottom-color:var(--wf-accent);font-weight:600;
}
[data-testid="stTabs"] [data-testid="stTabContent"]{padding-top:.1rem}

[data-testid="stMetric"]{padding:.35rem .1rem}
[data-testid="stMetricLabel"]{font-size:.74rem;color:var(--wf-muted)}
[data-testid="stMetricValue"]{font-size:1.32rem;font-weight:600;letter-spacing:-.02em;font-variant-numeric:tabular-nums}
[data-testid="stMetricDelta"]{font-size:.74rem}

[data-testid="stDataFrame"]{border:1px solid var(--wf-line);border-radius:10px;overflow:hidden}
[data-testid="stAlert"]{border-radius:10px;border-left:3px solid var(--wf-accent)}
[data-testid="stExpander"]{border:1px solid var(--wf-line);border-radius:10px;margin-top:.6rem}
[data-testid="stDivider"] hr{border-color:var(--wf-line)}
[data-testid="stDownloadButton"] button{border-radius:8px}

.wf-hero{padding:0 0 1.15rem;border-bottom:1px solid var(--wf-line);margin-bottom:.3rem}
.wf-eyebrow{font-size:.68rem;font-weight:600;letter-spacing:.16em;color:var(--wf-accent);text-transform:uppercase}
.wf-hero-title{font-size:1.85rem;line-height:1.3;font-weight:600;letter-spacing:-.01em;margin:.45rem 0 .35rem}
.wf-hero-desc{font-size:.9rem;line-height:1.75;color:var(--wf-muted);max-width:70ch}
.wf-hero-meta{font-size:.74rem;color:var(--wf-faint);margin-top:.5rem;font-variant-numeric:tabular-nums}

.wf-panel-head{height:86px;box-sizing:border-box;padding:0 2px 11px;border-bottom:1px solid var(--wf-line);margin-bottom:10px}
.wf-panel-badge{font-size:.66rem;font-weight:600;letter-spacing:.14em;color:var(--wf-accent);text-transform:uppercase;margin-bottom:5px}
.wf-panel-title{font-size:1.02rem;font-weight:600;line-height:1.3;letter-spacing:-.01em}
.wf-panel-sub{font-size:.76rem;color:var(--wf-muted);line-height:1.45;height:2.9em;overflow:hidden;margin-top:4px}

.wf-metrics{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:1px;background:var(--wf-line);
  border:1px solid var(--wf-line);border-radius:10px;overflow:hidden;margin-top:11px}
.wf-metric{background:#fff;padding:9px 13px;min-width:0}
.wf-metric-label{font-size:.72rem;color:var(--wf-muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.wf-metric-value{font-size:1.16rem;font-weight:600;letter-spacing:0;font-variant-numeric:tabular-nums lining-nums;
  font-feature-settings:"tnum" 1,"lnum" 1;margin-top:2px}

.wf-points{margin:11px 0 0;padding:0;list-style:none}
.wf-points li{position:relative;padding-left:14px;font-size:.77rem;color:var(--wf-muted);line-height:1.6}
.wf-points li::before{content:"";position:absolute;left:2px;top:.65em;width:4px;height:4px;border-radius:50%;background:var(--wf-accent)}
.wf-points-note{font-size:.7rem;color:var(--wf-faint);letter-spacing:.06em;margin:0 0 5px}
.wf-note{margin-top:1rem;padding:13px 18px;background:#F1F7F4;border:1px solid #D9E9E0;
  border-left:3px solid var(--wf-accent);border-radius:10px;font-size:.85rem;line-height:1.75;color:var(--wf-ink)}
.wf-note p{margin:0}
.wf-note p+p{margin-top:.6rem}
</style>
"""


def apply() -> None:
    """注入全局样式：固定霞鹜文楷 + 系统回退。放在 st.set_page_config 之后、任何内容之前。"""
    css = GLOBAL_CSS.replace("__WF_FONT__", FONT_LXGW).replace("__WF_IMPORT__", LXGW_IMPORT)
    st.markdown(css, unsafe_allow_html=True)


def font_stack() -> str:
    """给 iframe 播放器用的字体栈（与全局一致）。"""
    return FONT_LXGW


def hero(title: str, description: str, meta: str, eyebrow: str = "WAFERFLOW · SCHEDULING LAB") -> None:
    """页面头图：一条细线、一段留白，没有装饰性元素。"""
    st.markdown(
        '<div class="wf-hero">'
        f'<div class="wf-eyebrow">{html.escape(eyebrow)}</div>'
        f'<div class="wf-hero-title">{html.escape(title)}</div>'
        f'<div class="wf-hero-desc">{html.escape(description)}</div>'
        f'<div class="wf-hero-meta">{html.escape(meta)}</div>'
        "</div>",
        unsafe_allow_html=True,
    )


def panel_header(title: str, subtitle: str, badge: str) -> None:
    """左右算法面板共用的固定高度头部 —— 保证两侧动画从同一 y 开始。"""
    st.markdown(
        '<div class="wf-panel-head">'
        f'<div class="wf-panel-badge">{html.escape(badge)}</div>'
        f'<div class="wf-panel-title">{html.escape(title)}</div>'
        f'<div class="wf-panel-sub">{html.escape(subtitle)}</div>'
        "</div>",
        unsafe_allow_html=True,
    )


def metric_grid(items: list[tuple[str, str]]) -> None:
    """2×2 细线网格，替代半宽列里会被挤变形的原生 st.metric。"""
    cells = "".join(
        '<div class="wf-metric">'
        f'<div class="wf-metric-label">{html.escape(label)}</div>'
        f'<div class="wf-metric-value">{html.escape(value)}</div>'
        "</div>"
        for label, value in items
    )
    st.markdown(f'<div class="wf-metrics">{cells}</div>', unsafe_allow_html=True)


def points(label: str, items: list[str]) -> None:
    """策略要点，统一小字号和缩进，两侧等高。"""
    lis = "".join(f"<li>{html.escape(item)}</li>" for item in items)
    st.markdown(
        f'<div class="wf-points-note">{html.escape(label)}</div><ul class="wf-points">{lis}</ul>',
        unsafe_allow_html=True,
    )


def note(text: str) -> None:
    """结论提示块，用空行分段；配色与主色板一致，不用默认蓝色 alert。"""
    paras = "".join(f"<p>{html.escape(p)}</p>" for p in text.split("\n\n") if p.strip())
    st.markdown(f'<div class="wf-note">{paras}</div>', unsafe_allow_html=True)


__all__ = ["apply", "font_stack", "hero", "metric_grid", "note", "panel_header", "points"]
