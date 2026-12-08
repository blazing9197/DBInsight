import os, json, re, sqlite3
from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for, flash, jsonify
from dotenv import load_dotenv

load_dotenv()
app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "dbinsight-dev-key")
DB_PATH = os.getenv("DB_PATH", "dbinsight.db")

SCENARIOS = {
    "slow_orders": {
        "title": "电商订单查询变慢",
        "company": "星河商城",
        "role": "数据库运维工程师",
        "level": "中级",
        "description": "运营反馈订单列表加载时间从约 200ms 上升到 4.8s。订单表约 100 万行，近期业务量增长明显。",
        "symptoms": ["订单列表按 user_id 查询", "查询经常按 create_time 倒序排列", "订单表写入频繁", "当前仅有主键索引"],
        "sql": "SELECT id, user_id, status, total_amount, create_time FROM orders WHERE user_id = 1024 ORDER BY create_time DESC LIMIT 20;",
        "plan": "模拟执行计划：SCAN orders（全表扫描）；USE TEMP B-TREE FOR ORDER BY（额外排序）",
        "goal": "在改善订单查询性能的同时，控制索引维护成本，避免明显拖慢订单写入。"
    },
    "lock_wait": {
        "title": "订单更新出现锁等待",
        "company": "星河商城",
        "role": "数据库应用工程师",
        "level": "进阶",
        "description": "促销期间，订单状态更新接口出现超时。监控显示多个事务持有锁的时间偏长，部分事务还包含非必要查询。",
        "symptoms": ["事务持续时间偏长", "更新后执行了多条非必要查询", "并发请求增加", "应用侧出现请求超时"],
        "sql": "BEGIN; UPDATE orders SET status = 'PAID' WHERE id = 88001; SELECT * FROM orders WHERE user_id = 1024; COMMIT;",
        "plan": "场景线索：事务中包含额外查询；需要检查事务边界、锁持有时间和更新条件。",
        "goal": "缩短事务持锁时间，降低并发冲突，同时保证订单状态更新的一致性。"
    }
}

KNOWLEDGE = [
    {"title":"联合索引与最左前缀原则","content":"联合索引 (user_id, create_time) 可支持先按 user_id 等值过滤，再按 create_time 排序的查询。索引列顺序应结合过滤条件、排序条件和其他查询模式决定。"},
    {"title":"索引的成本","content":"索引可以减少读取数据的成本，但会占用磁盘空间，并增加 INSERT、UPDATE、DELETE 时的维护成本。高频写入表不应无依据地创建大量索引。"},
    {"title":"EXPLAIN 执行计划","content":"EXPLAIN 用于观察数据库如何访问数据。全表扫描、额外排序、低选择性条件等都可能提示优化方向，但需要结合数据分布、实际耗时和业务负载判断。"},
    {"title":"事务与锁","content":"事务应尽量短小，只把必须保证原子性的一组操作放在事务内。避免在事务中执行不必要的远程调用或耗时查询，并确保更新条件有合适索引。"},
    {"title":"索引验证","content":"索引创建后应使用 EXPLAIN 和真实数据量验证执行计划，并对比优化前后的查询耗时、写入开销和存储占用。"}
]

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    conn.execute("""CREATE TABLE IF NOT EXISTS orders (
        id INTEGER PRIMARY KEY, user_id INTEGER, status TEXT,
        total_amount REAL, create_time TEXT
    )""")
    conn.execute("""CREATE TABLE IF NOT EXISTS attempts (
        id INTEGER PRIMARY KEY AUTOINCREMENT, scenario TEXT, decision TEXT,
        rationale TEXT, impact TEXT, rollback TEXT, score INTEGER,
        feedback TEXT, created_at TEXT
    )""")
    count = conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
    if count == 0:
        # 可快速启动的演示数据，避免首次运行需要导入百万行
        rows = [(i, (i % 5000) + 1, ["NEW","PAID","SHIPPED","CLOSED"][i % 4],
                 round(30 + (i % 900) * 1.37, 2), f"2026-{(i%12)+1:02d}-{(i%28)+1:02d} 12:00:00")
                for i in range(1, 20001)]
        conn.executemany("INSERT INTO orders VALUES (?,?,?,?,?)", rows)
    conn.commit()
    conn.close()

def rag_retrieve(query, limit=3):
    terms = [x.lower() for x in re.findall(r'[\u4e00-\u9fff]+|[a-zA-Z_]+', query) if len(x) > 1]
    scored = []
    for item in KNOWLEDGE:
        text = (item["title"] + item["content"]).lower()
        score = sum(1 for term in terms if term in text)
        if score:
            scored.append((score, item))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [x[1] for x in scored[:limit]] or KNOWLEDGE[:2]

def local_ai_analysis(scenario, user_query):
    refs = rag_retrieve(user_query + " " + scenario["description"])
    joined = "\n".join(f"- {x['title']}：{x['content']}" for x in refs)
    if "slow" in scenario.get("key",""):
        advice = ("优先评估建立联合索引 (user_id, create_time)。它可能同时支持 user_id 等值过滤和 create_time 倒序访问，"
                  "减少全表扫描及额外排序。上线前先用 EXPLAIN 验证执行计划，并对比查询耗时、写入耗时和索引空间。")
    else:
        advice = ("优先缩短事务范围，将不需要参与原子性保证的查询移出事务；检查 UPDATE 条件列是否有合适索引，"
                  "并确认事务隔离级别与业务一致性要求。上线前通过并发测试观察锁等待和超时情况。")
    return {
        "summary": "根据当前场景线索，建议先定位主要成本，再选择可验证、可回滚的优化措施。",
        "diagnosis": advice,
        "risks": "新增索引会增加写入维护成本和存储占用；事务调整则必须确认不会破坏业务一致性。不要只凭单次测试直接上线。",
        "evidence": joined,
        "source": "本地 RAG 知识库（可运行演示模式）"
    }


def ai_analysis(scenario, user_query):
    # 可选接入 OpenAI 兼容接口；无密钥时使用本地 RAG
    api_key = os.getenv("OPENAI_API_KEY")
    base_url = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
    model = os.getenv("OPENAI_MODEL", "gpt-4o-mini")

    if api_key:
        try:
            import requests

            refs = rag_retrieve(user_query + " " + scenario["description"])
            context = "\n".join(
                x["title"] + "：" + x["content"] for x in refs
            )

            prompt = f"""你是企业数据库性能诊断导师。
请结合场景、SQL、执行线索和检索知识，分析用户的问题。

场景：{scenario['description']}
SQL：{scenario['sql']}
执行线索：{scenario['plan']}
检索知识：{context}
用户问题：{user_query}

请只返回一个合法的 JSON 对象，不要输出 Markdown 代码块或推理过程。
JSON 必须包含以下字段：
summary（结论）、diagnosis（原因分析）、risks（潜在风险）、evidence（依据）。
要求：中文回答，内容简洁，不要编造实际测量结果。"""

            resp = requests.post(
                base_url.rstrip("/") + "/chat/completions",
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json"
                },
                json={
                    "model": model,
                    "messages": [
                        {"role": "user", "content": prompt}
                    ],
                    "temperature": 1,
                    "max_tokens": 1200,
                    "reasoning_effort": "low"
                },
                timeout=90
            )

            resp.raise_for_status()

            message = resp.json()["choices"][0]["message"]
            content = message.get("content") or ""

            print("模型实际返回内容：", repr(content))

            # 提取 JSON 内容
            match = re.search(r'\{.*\}', content, re.S)

            if match:
                data = json.loads(match.group(0))

                data["source"] = f"大模型 + RAG（{model}）"
                return data
            else:
                print("模型返回内容不是预期的 JSON：", content[:1000])

        except Exception as e:
            print("智谱 API 调用失败：", repr(e))
            print(
                "模型原始返回：",
                content[:1000] if "content" in locals() else "暂无"
            )

    return local_ai_analysis(scenario, user_query)

           

def score_decision(decision, rationale, impact, rollback, scenario_key):
    """无 API Key 时使用的本地演示评分，不代表大模型评价。"""
    text = " ".join([decision, rationale, impact, rollback]).lower()
    score = 35
    keywords = ["联合索引","索引","explain","执行计划","验证","回滚","写入","事务","锁","一致性","监控","耗时","成本"]
    score += min(35, sum(4 for k in keywords if k.lower() in text))
    if len(rationale.strip()) >= 35: score += 10
    if len(impact.strip()) >= 20: score += 10
    if len(rollback.strip()) >= 15: score += 10
    if scenario_key == "slow_orders" and ("联合索引" in decision or "user_id, create_time" in decision):
        score += 5
    if scenario_key == "lock_wait" and ("事务" in decision or "事务" in rationale):
        score += 5
    return min(100, score)


def evaluate_decision_with_ai(decision, rationale, impact, rollback, scenario_key):
    """优先调用大模型，失败或未配置密钥时退回本地演示评分。"""
    scenario = SCENARIOS[scenario_key]
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    base_url = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
    model = os.getenv("OPENAI_MODEL", "gpt-4o-mini")

    if api_key:
        try:
            import requests
            query = "\n".join([decision, rationale, impact, rollback, scenario["description"]])
            refs = rag_retrieve(query, limit=5)
            knowledge = "\n".join(f"- {item['title']}：{item['content']}" for item in refs)
            prompt = f"""你是数据库课程的企业场景决策评审导师。请严格依据场景、学习者提交内容和检索知识评分，不要因为文字长或关键词多就给高分。
场景：{scenario['title']}。{scenario['description']}
目标：{scenario['goal']}
SQL：{scenario['sql']}
检索知识：
{knowledge}
学习者提交：
优化方案：{decision}
决策依据：{rationale}
预期收益与影响：{impact}
验证与回滚：{rollback}
请按四个维度评分，每项 0 到 25 分：
1. solution：方案合理性，是否针对场景根因、可执行且不过度设计。
2. rationale：技术依据，原理是否正确，是否结合场景线索。
3. impact：业务收益与风险，是否考虑读写性能、存储、数据一致性等相关影响。
4. validation：验证与回滚，是否有可量化指标、对照测试、回归和可执行回滚。
总分必须等于四项分数之和。指出真实优点和具体缺口，不得编造测试数据。
只输出 JSON，不要 Markdown 代码块，格式：{{"score":整数,"dimensions":{{"solution":整数,"rationale":整数,"impact":整数,"validation":整数}},"strengths":["..."],"improvements":["..."],"feedback":"..."}}"""
            resp = requests.post(base_url.rstrip("/") + "/chat/completions",
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json={"model": model, "messages": [{"role": "user", "content": prompt}], "temperature": 0.1},
                timeout=90)
            resp.raise_for_status()
            content = resp.json()["choices"][0]["message"]["content"]
            match = re.search(r"\{.*\}", content, re.S)
            if not match:
                raise ValueError("模型未返回有效 JSON")
            data = json.loads(match.group(0))
            dims = data.get("dimensions", {})
            keys = ["solution", "rationale", "impact", "validation"]
            dims = {key: max(0, min(25, int(dims[key]))) for key in keys}
            data["dimensions"] = dims
            data["score"] = sum(dims.values())
            data["strengths"] = data.get("strengths", [])[:4]
            data["improvements"] = data.get("improvements", [])[:5]
            data["feedback"] = data.get("feedback", "已完成大模型决策评估。")
            data["score_source"] = f"大模型 + RAG（{model}）"
            return data
        except Exception as exc:
            print(f"大模型决策评分失败，切换本地评分：{exc}")

    score = score_decision(decision, rationale, impact, rollback, scenario_key)
    dimensions = {
        "solution": min(25, 8 + (10 if len(decision.strip()) >= 35 else 0) + (7 if any(x in decision for x in ["索引", "事务", "锁"]) else 0)),
        "rationale": min(25, 5 + (10 if len(rationale.strip()) >= 35 else 0) + (10 if any(x in rationale for x in ["原理", "最左前缀", "执行计划", "锁"]) else 0)),
        "impact": min(25, 5 + (10 if len(impact.strip()) >= 20 else 0) + (10 if any(x in impact for x in ["成本", "写入", "存储", "一致性", "风险"]) else 0)),
        "validation": min(25, 5 + (10 if len(rollback.strip()) >= 15 else 0) + (10 if any(x in rollback for x in ["EXPLAIN", "耗时", "回归", "回滚", "指标"]) else 0))
    }
    return {"score": score, "dimensions": dimensions,
        "strengths": ["已填写优化方案、技术依据、业务影响及验证回滚内容。"],
        "improvements": ["本地模式无法判断技术论证是否正确。", "建议配置大模型 API Key，获得针对内容本身的评价。"],
        "feedback": "当前为本地规则演示评分，主要检查内容完整度和关键词；不能替代大模型语义评审。",
        "score_source": "本地规则评分（演示模式）"}

@app.route("/")
def index():
    conn = get_db()
    total = conn.execute("SELECT COUNT(*) FROM attempts").fetchone()[0]
    best = conn.execute("SELECT COALESCE(MAX(score),0) FROM attempts").fetchone()[0]
    recent = conn.execute("SELECT * FROM attempts ORDER BY id DESC LIMIT 5").fetchall()
    conn.close()
    return render_template("index.html", scenarios=SCENARIOS, total=total, best=best, recent=recent)

@app.route("/scenario/<key>")
def scenario_page(key):
    if key not in SCENARIOS: return redirect(url_for("index"))
    scenario = dict(SCENARIOS[key]); scenario["key"] = key
    conn = get_db()
    plan = conn.execute("EXPLAIN QUERY PLAN " + scenario["sql"].replace("SELECT id, user_id, status, total_amount, create_time FROM orders WHERE user_id = 1024 ORDER BY create_time DESC LIMIT 20;",
        "SELECT id, user_id, status, total_amount, create_time FROM orders WHERE user_id = 1024 ORDER BY create_time DESC LIMIT 20;")).fetchall() if key == "slow_orders" else []
    conn.close()
    return render_template("scenario.html", scenario=scenario, plan=plan)

@app.route("/api/diagnose", methods=["POST"])
def diagnose():
    data = request.get_json(force=True)
    key = data.get("scenario","slow_orders")
    if key not in SCENARIOS: return jsonify({"error":"未知场景"}), 400
    scenario = dict(SCENARIOS[key]); scenario["key"] = key
    result = ai_analysis(scenario, data.get("query","请分析这个数据库问题"))
    return jsonify(result)

@app.route("/decision", methods=["POST"])
def decision():
    key = request.form.get("scenario","slow_orders")
    if key not in SCENARIOS: return redirect(url_for("index"))
    decision_text = request.form.get("decision","")
    rationale = request.form.get("rationale","")
    impact = request.form.get("impact","")
    rollback = request.form.get("rollback","")
    evaluation = evaluate_decision_with_ai(decision_text, rationale, impact, rollback, key)
    score = evaluation["score"]
    feedback = evaluation["feedback"]
    conn = get_db()
    conn.execute("INSERT INTO attempts(scenario,decision,rationale,impact,rollback,score,feedback,created_at) VALUES(?,?,?,?,?,?,?,?)",
        (key,decision_text,rationale,impact,rollback,score,feedback,datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
    conn.commit(); conn.close()
    return render_template("result.html", score=score, feedback=feedback, decision=decision_text,
        rationale=rationale, impact=impact, rollback=rollback, scenario=SCENARIOS[key], evaluation=evaluation)

@app.route("/report")
def report():
    conn = get_db()
    rows = conn.execute("SELECT * FROM attempts ORDER BY id DESC").fetchall()
    best = conn.execute("SELECT COALESCE(MAX(score),0) FROM attempts").fetchone()[0]
    conn.close()
    return render_template("report.html", rows=rows, best=best)

@app.route("/health")
def health():
    return jsonify({"status":"ok","app":"DBInsight","time":datetime.now().isoformat()})


# 应用启动时初始化数据库，兼容 Gunicorn 部署
init_db()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT",5000)), debug=True)
