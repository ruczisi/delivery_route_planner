# 通用配送线路自动规划小应用

本项目基于 Flask（后端）+ Element（前端UI），实现通用的配送线路自动规划、可视化与数据导出。

## 主要特性
- 支持上传配送点清单（xlsx/csv）
- 支持填写配送基地/仓库地址
- 自动地理编码、缺失补全
- 智能线路分组与排序
- 线路表生成与导出
- 地图可视化（高德/Leaflet等）
- 前后端集成，轻量易用

## 目录结构
- app.py（主后端入口）
- templates/（前端页面模板，Element UI）
- static/（静态资源）
- .github/copilot-instructions.md

## 快速开始
1. 进入项目目录，激活虚拟环境：
   ```pwsh
   cd delivery_route_planner
   .\venv\Scripts\activate
   ```
2. 启动后端：
   ```pwsh
   python app.py
   ```
3. 浏览器访问 http://127.0.0.1:5000

## 依赖
- Flask
- Element UI（CDN/本地均可）

---
如需二次开发，请参考 copilot-instructions.md 及设计文档。
