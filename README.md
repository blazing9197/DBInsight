# DBInsight 企业数据库诊断与优化训练平台

## 1. 项目简介
DBInsight 面向数据库原理与应用课程，模拟电商企业数据库故障。学习者需要阅读业务现象、SQL 和执行线索，借助 AI + RAG 完成诊断，再提交包含决策依据、业务影响、验证与回滚方案的企业决策。平台保存练习记录并计算历史最高分。

## 2. 当前包含的功能
1. 企业故障场景模拟：订单查询变慢、订单更新锁等待。
2. AI 智能诊断：检索内置数据库知识库，结合场景输出诊断、风险和验证建议。
3. 企业决策评估：提交开放式优化方案，不是选择题；按方案完整度和关键知识点给出形成性评分。
4. 学习报告：记录练习次数、每次得分和历史最高分。

## 3. 环境要求
Python 3.9+。首次运行需要联网安装 requirements.txt 中的依赖。默认使用 SQLite 演示数据，开箱即用；项目保留了真实大模型接口配置入口。

## 4. 启动方式
### macOS / Linux
```bash
cd DBInsight
chmod +x run.sh
./run.sh
```
### Windows
双击 `run.bat`，或在终端执行：
```bat
py -m venv .venv
.venv\\Scripts\\activate
pip install -r requirements.txt
copy .env.example .env
py app.py
```
浏览器访问 http://127.0.0.1:5000
健康检查：http://127.0.0.1:5000/health

## 5. 可选接入真实大模型
复制 `.env.example` 为 `.env`，填写 OpenAI 兼容服务商提供的 API Key、Base URL 和模型名。没有配置 API Key 时，AI 诊断使用内置 RAG 知识库和本地规则生成，网站其他功能不受影响。不要把真实 API Key 提交到公开代码仓库。

## 6. 数据与技术说明
- Web：Flask + Jinja2 + HTML/CSS/JavaScript
- 数据持久化：SQLite（本地演示），自动生成演示订单数据及练习记录
- AI：可选 OpenAI 兼容 Chat Completions API
- RAG：内置课程知识片段，按关键词检索后注入提示词
- 决策评分：基于方案内容完整度和数据库关键概念的形成性评价，不等同于专家审核
- SQL 执行计划：页面展示 SQLite 演示环境执行计划；企业 MySQL 场景的优化结论需在 MySQL 中用 EXPLAIN、真实数据和压测复核

## 7. 演示建议
1. 打开“电商订单查询变慢”。
2. 阅读业务背景、SQL 和执行线索。
3. 在 AI 诊断框输入问题，查看检索知识和建议。
4. 在企业决策区填写优化方案、依据、影响、验证与回滚。
5. 提交后查看得分，再到学习报告查看历史记录。

## 8. 后续可扩展
可将 SQLite 替换为 MySQL；将知识库扩充为课程讲义、企业案例和 MySQL 文档；增加真正的向量 Embedding 检索、用户登录、教师端统计和更严格的评分 Rubric。
