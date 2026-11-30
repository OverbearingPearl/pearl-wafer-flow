# 本项目自己加的目标。Makefile 归 ci 的模板管，重新 bootstrap 会覆盖它；
# 这个文件不会被碰，所以站点相关的东西放这里。
#
# HELP_EXTRA 让 `make help' 把它们排在 ci 的目标后面。

HELP_EXTRA = help-extra

.PHONY: site preview help-extra

site:
	@uv run python -m wafer_flow.ui.site_build --out build/site

# 静态页要经 HTTP 打开：页面会 fetch pkg.zip，file:// 下被 CORS 拦掉，
# 只会看到"加载失败"。
preview: site
	@echo "preview: http://localhost:8000/  (Ctrl-C 停止)"
	@uv run python -m http.server 8000 --directory build/site

help-extra:
	@echo "make site              build the browser demo into build/site"
	@echo "make preview           build it and serve it on :8000"
