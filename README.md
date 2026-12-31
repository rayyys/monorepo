# AskData

自然语言数据分析台：用大白话提问，它自己写 SQL、算数、出图、给结论。

![AskData 界面](docs/screenshot.png)

## 特性

- **提问 → SQL → 执行 → 图表 → 结论** 全链路打通
- **两种模式**：未配置 API Key 时走内置演示引擎（mock）；配置后接 DeepSeek
- **SQL 安全守卫**：只允许单条 `SELECT` / `WITH`，禁词拦截，自动 `LIMIT 200`，5 秒超时，只读连接
- **报错自愈**：SQL 执行失败会把报错回传给模型重写一次
- **SSE 流式**：结论逐字输出，前端带自动回退到同步接口
- **可扩展**：手写工具调用循环、MCP 服务（可选）

## 技术栈

| 层 | 技术 |
| --- | --- |
| 前端 | Vue 3 + Vite + TypeScript + ECharts 5 |
| 后端 | FastAPI + SQLite + pandas（仅导入用） |
| 模型 | DeepSeek（OpenAI 兼容协议） |

## 目录

```
web/      Vue 3 + Vite + TS + ECharts 前端
server/   FastAPI 后端 + SQLite
docs/     计划书、路线、接口契约、指标口径、演示脚本、学习日志
```

## 快速开始

### 1. 后端（单进程即可托管前端）

```bash
cd server
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python scripts/seed.py          # 生成 data/app.db（订单 200 / 客户 20 / 城市 30）
cp .env.example .env                          # 不填 Key 也能跑，自动进入演示模式
.venv/Scripts/python -m uvicorn app.main:app --port 8000
```

打开 <http://127.0.0.1:8000/>

> 需要先有构建产物 `web/dist`：如果还没构建，执行一遍 `cd web && npm install && npm run build`。

### 2. 前端开发模式（可选，热更新）

```bash
cd web
npm install
npm run dev        # http://127.0.0.1:5173 ，/api 代理到 127.0.0.1:8000
```

### 3. 接入真实模型

把 `server/.env.example` 复制为 `server/.env`，填入 `LLM_API_KEY`，重启后端即可：

```
LLM_BASE_URL=https://api.deepseek.com
LLM_API_KEY=sk-xxxx
LLM_MODEL=deepseek-chat
```

顶栏状态会从「演示模式 · 本地引擎」变成「模型已连接」。

## 示例问题

- 上个月哪个城市单量最高？
- 各城市平均运费对比
- 按月份看营收趋势
- 拼车订单占比多少？
- 华东区 Top 5 客户是谁？
- 发往杭州最多的货主是谁？

## 测试

```bash
cd server && .venv/Scripts/python -m pytest -q
```

## 文档

- 计划书：[docs/plan.md](docs/plan.md)
- 路线摘要：[docs/roadmap.md](docs/roadmap.md)
- 接口契约：[docs/api.md](docs/api.md)
- 指标口径字典：[docs/metrics.md](docs/metrics.md)
- 5 分钟演示脚本：[docs/demo-script.md](docs/demo-script.md)
- 学习日志模板：[docs/logs/README.md](docs/logs/README.md)
