#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
简历-JD 匹配度引擎（tencent-meeting-hr-interview skill，v2.0 Phase 0）

把"筛简历"这个 HR 最痛的环节前置：从 JD 提取技能/年限/领域要求，与候选人简历比对，
输出 0-100 匹配度 + 分级 + 推荐结论，支持批量候选人排序。

匹配度算法（确定性，可复现，agent 可调整权重）：
  - 技能匹配  50%：JD 技能关键词 -> 简历命中数 / 总数
  - 经验匹配  20%：JD 年限要求 vs 简历体现年限（达标满分，不足按比例）
  - 领域匹配  20%：JD 行业/业务领域关键词命中
  - 亮点加成 10%：高相关项目经验（命中 JD 深度关键词）额外加分，上限 100

分级阈值：A(>=85) / B(70-84) / C(55-69) / D(<55)
推荐结论：A|B -> recommend_interview；C -> borderline；D -> not_recommended

输出 screening.json：
  {
    "interview_id": "...",
    "candidate_name": "张三",
    "position_title": "Java 后端工程师",
    "match_score": 78,
    "match_grade": "B+",
    "recommendation": "recommend_interview",
    "matched_skills": ["Java", "Spring", "MySQL"],
    "missing_skills": ["Kafka", "微服务"],
    "matched_experience": ["订单系统重构 3 年"],
    "experience_gap": null,
    "highlights": ["高并发场景", "分布式架构"],
    "risk_flags": [],
    "component_scores": {"skill": 80, "experience": 100, "domain": 60, "highlight": 70},
    "weights": {"skill": 0.5, "experience": 0.2, "domain": 0.2, "highlight": 0.1},
    "analyzed_at": "..."
  }

用法（CLI）：
  python scripts/resume_matcher.py --resume resume.txt --jd jd.txt --name 张三 --position "Java后端"
  python scripts/resume_matcher.py --resume-dir ./resumes/ --jd jd.txt --position "Java后端" --rank
  python scripts/resume_matcher.py --resume resume.txt --jd jd.txt --weights 0.5,0.2,0.2,0.1

仅依赖标准库。
"""

import argparse
import json
import math
import os
import re
import sys
import tempfile
from datetime import datetime, timezone, timedelta

# Windows 控制台 UTF-8 修复
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

CST = timezone(timedelta(hours=8))


def now_cst():
    return datetime.now(CST).strftime("%Y-%m-%dT%H:%M:%S+08:00")


# ---------------------------------------------------------------------------
# 常量
# ---------------------------------------------------------------------------

# 默认权重（和为 1.0）
DEFAULT_WEIGHTS = {"skill": 0.5, "experience": 0.2, "domain": 0.2, "highlight": 0.1}

# 分级阈值
GRADE_THRESHOLDS = [(85, "A"), (70, "B"), (55, "C")]


def grade_with_suffix(score):
    """分级带 + 后缀：>=85 A, 75-84 B+, 70-74 B, 60-69 C+, 55-59 C, 50-54 D+, <50 D。"""
    for threshold, base in GRADE_THRESHOLDS:
        if score >= threshold:
            if base == "A":
                return "A"
            # B/C：>= 阈值+5 加 +（70-74=B, 75-84=B+, 55-59=C, 60-69=C+）
            if score >= threshold + 5:
                return base + "+"
            return base
    # <55
    if score >= 50:
        return "D+"
    return "D"


def recommend_for_grade(grade):
    """从 grade 推导推荐结论。"""
    base = grade.rstrip("+")
    if base in ("A", "B"):
        return "recommend_interview"
    if base == "C":
        return "borderline"
    return "not_recommended"


# ---------------------------------------------------------------------------
# 内置技能词典（覆盖常见技术栈，可扩展）
# ---------------------------------------------------------------------------

# 技能词典：标准化名 -> 匹配变体列表（小写）。命中任一变体即视为具备该技能。
SKILL_DICTIONARY = {
    # 后端语言
    "Java": ["java", "jdk", "jvm", "spring", "springboot", "spring boot", "mybatis"],
    "Python": ["python", "django", "flask", "fastapi"],
    "Go": ["golang", "go语言", " go "],
    "C++": ["c++", "cpp", "c/c++"],
    "C#": ["c#", ".net", "csharp"],
    "PHP": ["php", "laravel", "thinkphp"],
    "Node.js": ["node.js", "nodejs", "node js", "express", "koa"],
    "Rust": ["rust"],
    # 前端
    "JavaScript": ["javascript", "js", "es6", "ecmascript"],
    "TypeScript": ["typescript", "ts"],
    "React": ["react", "reactjs", "react.js"],
    "Vue": ["vue", "vuejs", "vue.js"],
    "Angular": ["angular"],
    "HTML/CSS": ["html", "css", "html5", "css3"],
    # 数据库
    "MySQL": ["mysql"],
    "PostgreSQL": ["postgresql", "postgres", "pgsql"],
    "Redis": ["redis"],
    "MongoDB": ["mongodb", "mongo"],
    "Oracle": ["oracle"],
    "SQL Server": ["sql server", "sqlserver", "mssql"],
    # 大数据
    "Kafka": ["kafka"],
    "Hadoop": ["hadoop"],
    "Spark": ["spark"],
    "Flink": ["flink"],
    "Elasticsearch": ["elasticsearch", "es", "elastic"],
    "HBase": ["hbase"],
    "Hive": ["hive"],
    # 云与运维
    "Docker": ["docker", "容器化"],
    "Kubernetes": ["kubernetes", "k8s"],
    "AWS": ["aws", "amazon web services"],
    "Azure": ["azure"],
    "阿里云": ["阿里云", "aliyun", "alibaba cloud"],
    "腾讯云": ["腾讯云", "tencent cloud"],
    "Linux": ["linux", "unix"],
    "CI/CD": ["ci/cd", "jenkins", "gitlab ci", "github actions", "持续集成"],
    # 架构与中间件
    "微服务": ["微服务", "microservice", "micro-service"],
    "分布式": ["分布式", "distributed"],
    "消息队列": ["消息队列", "mq", "rabbitmq", "rocketmq", "activemq"],
    "Nginx": ["nginx"],
    "Tomcat": ["tomcat"],
    # 测试
    "自动化测试": ["自动化测试", "selenium", "pytest", "unittest", "junit"],
    "性能测试": ["性能测试", "jmeter", "loadrunner", "压测"],
    # 软技能相关
    "项目管理": ["项目管理", "pmo", "pmp", "scrum", "敏捷"],
    "数据分析": ["数据分析", "sql", "tableau", "powerbi", "excel"],
    "机器学习": ["机器学习", "machine learning", "ml", "深度学习", "deep learning", "pytorch", "tensorflow"],
    "AI": ["ai", "人工智能", "nlp", "大模型", "llm", "gpt"],
}

# 领域/行业关键词（用于领域匹配维度）
DOMAIN_KEYWORDS = {
    "电商": ["电商", "电子商务", "订单", "购物车", "支付", "交易", "商品"],
    "金融": ["金融", "银行", "证券", "基金", "保险", "风控", "反欺诈", "信贷"],
    "广告": ["广告", "ad", "营销", "dsp", "ssp", "程序化购买"],
    "社交": ["社交", "即时通讯", "im", "feed", "社区"],
    "游戏": ["游戏", "game", "unity", "unreal", "cocos"],
    "教育": ["教育", "在线教育", "k12", "课程", "学习"],
    "医疗": ["医疗", "健康", "医院", "医药", "诊疗"],
    "物流": ["物流", "仓储", "配送", "供应链", "运力"],
    "SaaS": ["saas", "云服务", "b端", "企业服务"],
    "内容": ["内容", "资讯", "媒体", "短视频", "直播", "视频"],
}

# 风险信号正则
RISK_PATTERNS = {
    "频繁跳槽": re.compile(r"(\d{4})[.\-/年]\s*\d{1,2}"),  # 粗略，需结合多段经历判断
}


# ---------------------------------------------------------------------------
# 文本预处理与提取
# ---------------------------------------------------------------------------

def normalize_text(text):
    """统一小写 + 全角转半角，便于匹配。"""
    if not text:
        return ""
    # 全角转半角（常见标点）
    fullwidth = "ＡＢＣＤＥＦＧＨＩＪＫＬＭＮＯＰＱＲＳＴＵＶＷＸＹＺａｂｃｄｅｆｇｈｉｊｋｌｍｎｏｐｑｒｓｔｕｖｗｘｙｚ０１２３４５６７８９"
    halfwidth = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
    trans = str.maketrans(fullwidth, halfwidth)
    text = text.translate(trans)
    return text.lower()


def extract_skills_from_text(text, skill_dict=None):
    """从文本中提取命中的技能（标准化名集合）。

    返回 set of 标准化技能名。
    """
    skill_dict = skill_dict or SKILL_DICTIONARY
    normalized = normalize_text(text)
    hit = set()
    for std_name, variants in skill_dict.items():
        for v in variants:
            # 用词边界匹配英文，中文直接 in
            if re.search(r"[a-z0-9]", v):
                # 英文/数字变体：加词边界避免误命中（如 "es" 会误命中 "yes"）
                pattern = r"(?<![a-z0-9])" + re.escape(v) + r"(?![a-z0-9])"
                if re.search(pattern, normalized):
                    hit.add(std_name)
                    break
            else:
                # 中文变体：直接子串
                if v in normalized:
                    hit.add(std_name)
                    break
    return hit


def extract_domain_keywords(text):
    """提取文本中命中的领域关键词，返回 set of 领域名。"""
    normalized = normalize_text(text)
    hit = set()
    for domain, keywords in DOMAIN_KEYWORDS.items():
        for kw in keywords:
            if kw.lower() in normalized:
                hit.add(domain)
                break
    return hit


def extract_years(text):
    """从文本提取年限要求/体现年限。

    优先匹配 "X 年经验"/"X年以上"/"X-Y年" 等模式，返回最大年限整数。
    """
    if not text:
        return 0
    patterns = [
        r"(\d+)\s*[-~至到]+\s*(\d+)\s*年",         # 3-5年
        r"(\d+)\s*[ +]*年以上",                      # 5年以上
        r"(\d+)\s*年(?:经验|工作)",                  # 5年经验
        r"经验[：:]\s*(\d+)\s*年",                   # 经验：5年
    ]
    years = []
    for p in patterns:
        for m in re.finditer(p, text):
            if p.startswith(r"(\d+)\s*[-~"):
                years.append(int(m.group(2)))  # 取区间上限
            else:
                years.append(int(m.group(1)))
    return max(years) if years else 0


# ---------------------------------------------------------------------------
# 匹配度计算
# ---------------------------------------------------------------------------

def compute_skill_score(jd_skills, resume_skills):
    """技能匹配分：命中数 / JD 要求总数 * 100。

    若 JD 无可识别技能（返回 0 个），该维度按 60 分中性给（无法判断）。
    """
    if not jd_skills:
        return 60.0  # JD 无技能关键词，中性
    matched = jd_skills & resume_skills
    return len(matched) / len(jd_skills) * 100


def compute_experience_score(jd_years, resume_years):
    """经验匹配分：达标满分，不足按比例。

    jd_years 为 0（无年限要求）时满分 100。
    """
    if jd_years == 0:
        return 100.0
    if resume_years <= 0:
        resume_years = _infer_years_from_text_fallback()  # 当前无文本，返回 0
    if resume_years >= jd_years:
        return 100.0
    return resume_years / jd_years * 100


def _infer_years_from_text_fallback():
    """占位：未来可从简历全文更细致推断年限。当前返回 0。"""
    return 0


def infer_resume_years(resume_text):
    """从简历文本推断工作年限。

    策略：取所有"X-Y年""X年经验""X年以上"中的最大值；
    若无明确年限，统计工作经历段数 × 1.5（粗略估计）。
    """
    years = extract_years(resume_text)
    if years > 0:
        return years
    # 回退：统计形如 "2019.06 - 2022.08" 的经历段数
    seg_pattern = re.compile(r"20\d{2}[.\-/年]\s*\d{0,2}\s*[-—~至到]+\s*20\d{2}|至今|present")
    segs = seg_pattern.findall(resume_text or "")
    return min(len(segs) * 2, 15)  # 每段约 2 年，上限 15


def compute_domain_score(jd_domains, resume_domains):
    """领域匹配分：命中领域数 / JD 领域总数 * 100。"""
    if not jd_domains:
        return 60.0  # JD 无领域关键词，中性
    matched = jd_domains & resume_domains
    return len(matched) / len(jd_domains) * 100


def compute_highlight_score(jd_text, resume_text, matched_skills):
    """亮点加成分：评估简历中与 JD 深度相关的项目经验。

    命中 JD 中带"深度""架构""主导""核心"等强信号的技能，且简历有量化成果（数字+提升/优化），
    给 60-100 分；命中越多分越高。
    """
    if not jd_text or not resume_text:
        return 50.0
    score = 50.0
    resume_norm = normalize_text(resume_text)
    jd_norm = normalize_text(jd_text)

    # 信号 1：简历有量化成果（如 "提升 30%"、"日活百万"、"qps 万级"）
    quant_patterns = [
        r"\d+[%％]",                      # 百分比
        r"\d[\d,]*万",                    # 万级
        r"\d[\d,.]*亿",
        r"qps\s*\d",                      # QPS
        r"日活|月活|dau|mau",
        r"提升|优化|降低|减少",
    ]
    quant_hits = sum(1 for p in quant_patterns if re.search(p, resume_norm))
    score += min(quant_hits * 8, 25)  # 最多 +25

    # 信号 2：JD 强调深度关键词，简历命中
    depth_kw = ["架构", "主导", "核心", "从零", "0到1", "重构", "高并发", "高可用"]
    jd_depth = [kw for kw in depth_kw if kw in jd_norm]
    if jd_depth:
        resume_depth_hits = sum(1 for kw in jd_depth if kw in resume_norm)
        score += min(resume_depth_hits * 5, 15)  # 最多 +15

    # 信号 3：匹配技能数多（>5 个技能视为广度好）
    if len(matched_skills) >= 8:
        score += 5
    elif len(matched_skills) >= 5:
        score += 3

    return min(score, 100.0)


def match_resume(resume_text, jd_text, weights=None):
    """计算简历-JD 匹配度，返回完整 screening 结果 dict（不含 interview_id/候选信息）。"""
    weights = weights or DEFAULT_WEIGHTS
    # 校验权重
    if abs(sum(weights.values()) - 1.0) > 0.05:
        raise ValueError(f"权重之和应为 1.0（±0.05），实际为 {sum(weights.values()):.3f}")

    jd_skills = extract_skills_from_text(jd_text)
    resume_skills = extract_skills_from_text(resume_text)
    jd_domains = extract_domain_keywords(jd_text)
    resume_domains = extract_domain_keywords(resume_text)
    jd_years = extract_years(jd_text)
    resume_years = infer_resume_years(resume_text)

    matched_skills = jd_skills & resume_skills
    missing_skills = jd_skills - resume_skills
    matched_domains = jd_domains & resume_domains

    skill_score = compute_skill_score(jd_skills, resume_skills)
    exp_score = compute_experience_score(jd_years, resume_years)
    domain_score = compute_domain_score(jd_domains, resume_domains)
    highlight_score = compute_highlight_score(jd_text, resume_text, matched_skills)

    component = {"skill": skill_score, "experience": exp_score,
                 "domain": domain_score, "highlight": highlight_score}

    total = (skill_score * weights["skill"] + exp_score * weights["experience"]
             + domain_score * weights["domain"] + highlight_score * weights["highlight"])
    total = round(min(total, 100.0))

    grade = grade_with_suffix(total)
    recommendation = recommend_for_grade(grade)

    # 经验差距描述
    exp_gap = None
    if jd_years > 0 and resume_years < jd_years:
        exp_gap = f"JD 要求 {jd_years} 年，简历体现约 {resume_years} 年（差 {jd_years - resume_years} 年）"

    # 亮点：命中的领域 + 量化成果标记
    highlights = list(matched_domains)
    if re.search(r"\d+[%％]|\d[\d,]*万", normalize_text(resume_text)):
        highlights.append("有量化成果")

    # 风险标记（粗略）
    risk_flags = []
    # 频繁跳槽：工作段数 > 4
    seg_pattern = re.compile(r"20\d{2}[.\-/年]\s*\d{0,2}\s*[-—~至到]+\s*20\d{2}|至今|present")
    segs = seg_pattern.findall(resume_text or "")
    if len(segs) >= 5:
        risk_flags.append(f"工作经历段数较多（{len(segs)} 段），建议关注稳定性")
    # 空窗期检测较复杂，留待 agent 判断

    # 匹配的经历描述
    matched_experience = []
    if jd_years > 0 and resume_years >= jd_years:
        matched_experience.append(f"工作年限达标（{resume_years} 年 >= JD 要求 {jd_years} 年）")

    return {
        "match_score": total,
        "match_grade": grade,
        "recommendation": recommendation,
        "matched_skills": sorted(matched_skills),
        "missing_skills": sorted(missing_skills),
        "matched_domains": sorted(matched_domains),
        "matched_experience": matched_experience,
        "experience_gap": exp_gap,
        "highlights": highlights,
        "risk_flags": risk_flags,
        "component_scores": {k: round(v, 1) for k, v in component.items()},
        "weights": weights,
        "jd_extracted": {"skills": sorted(jd_skills), "domains": sorted(jd_domains), "years": jd_years},
        "resume_extracted": {"skills": sorted(resume_skills), "domains": sorted(resume_domains), "years": resume_years},
    }


# ---------------------------------------------------------------------------
# 文件 IO
# ---------------------------------------------------------------------------

def atomic_write_json(path, data):
    """原子写 JSON。"""
    d = os.path.dirname(os.path.abspath(path))
    if d and not os.path.exists(d):
        os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d or ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def write_screening(result, interview_dir, interview_id=None):
    """把 match 结果写成 screening.json，补 interview_id 与 analyzed_at。"""
    result["interview_id"] = interview_id or ""
    result["analyzed_at"] = now_cst()
    out = os.path.join(interview_dir, "screening.json")
    atomic_write_json(out, result)
    return out


# ---------------------------------------------------------------------------
# 批量处理
# ---------------------------------------------------------------------------

def rank_candidates(resume_texts_by_name, jd_text, weights=None):
    """批量评估多份简历，按匹配度降序返回。

    resume_texts_by_name: {候选人名: 简历文本}
    返回 [(name, result_dict), ...] 按 match_score 降序。
    """
    results = []
    for name, text in resume_texts_by_name.items():
        try:
            r = match_resume(text, jd_text, weights)
            r["candidate_name"] = name
            results.append((name, r))
        except Exception as e:
            results.append((name, {"error": str(e), "match_score": 0}))
    results.sort(key=lambda x: x[1].get("match_score", 0), reverse=True)
    return results


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _parse_weights(s):
    """解析 0.5,0.2,0.2,0.1 -> {skill, experience, domain, highlight}。"""
    if not s:
        return None
    parts = [float(x) for x in s.split(",")]
    if len(parts) != 4:
        raise ValueError("--weights 需 4 个逗号分隔值（skill,experience,domain,highlight）")
    return {"skill": parts[0], "experience": parts[1],
            "domain": parts[2], "highlight": parts[3]}


def _read_text(path):
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def cli_single(args):
    resume = _read_text(args.resume)
    jd = _read_text(args.jd)
    weights = _parse_weights(args.weights)
    result = match_resume(resume, jd, weights)
    result["candidate_name"] = args.name or ""
    result["position_title"] = args.position or ""

    out_dir = args.out_dir or "."
    out = write_screening(result, out_dir, interview_id=args.interview_id)

    print(f"[匹配结果] {args_name_display(args.name)} | {args.position or '岗位'}")
    print(f"  匹配度: {result['match_score']} ({result['match_grade']})")
    print(f"  推荐: {result['recommendation']}")
    print(f"  命中技能({len(result['matched_skills'])}): {', '.join(result['matched_skills']) or '无'}")
    print(f"  缺失技能({len(result['missing_skills'])}): {', '.join(result['missing_skills']) or '无'}")
    if result["experience_gap"]:
        print(f"  经验差距: {result['experience_gap']}")
    print(f"  分项: 技能{result['component_scores']['skill']:.0f} "
          f"经验{result['component_scores']['experience']:.0f} "
          f"领域{result['component_scores']['domain']:.0f} "
          f"亮点{result['component_scores']['highlight']:.0f}")
    print(f"  报告 -> {out}")
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))


def args_name_display(name):
    return name or "(未命名)"


def _slugify(name):
    """候选人姓名/岗位生成目录安全的 slug（中文保留，小写，空格转 -）。"""
    import re
    s = str(name or "").strip().lower()
    s = re.sub(r"\s+", "-", s)
    s = re.sub(r"[^\w一-鿿\-]", "", s)
    return re.sub(r"-{2,}", "-", s).strip("-")


def cli_rank(args):
    """批量评估目录下所有简历，输出排序表。

    指定 --out-dir 时，为每名候选人写入 <out-dir>/<interview-id>/screening.json，
    供 Phase 3 出题（读 missing_skills）与多候选人对比（读 match_score）使用。
    """
    jd = _read_text(args.jd)
    weights = _parse_weights(args.weights)

    resume_files = sorted(
        f for f in os.listdir(args.resume_dir)
        if f.lower().endswith((".txt", ".md"))
    )
    if not resume_files:
        print(f"[警告] 目录 {args.resume_dir} 无 .txt/.md 简历文件")
        return

    texts = {}
    for fname in resume_files:
        name = os.path.splitext(fname)[0]
        texts[name] = _read_text(os.path.join(args.resume_dir, fname))

    ranked = rank_candidates(texts, jd, weights)
    print(f"[批量筛选] 共 {len(ranked)} 名候选人，岗位={args.position or '未指定'}")
    print(f"{'排名':<4} {'候选人':<12} {'匹配度':<6} {'等级':<4} {'推荐':<22} {'缺失关键技能'}")
    print("-" * 90)

    pos_slug = _slugify(args.position_slug or args.position or "position")
    written = []
    for i, (name, r) in enumerate(ranked, 1):
        if "error" in r:
            print(f"{i:<4} {name:<12} [ERROR] {r['error']}")
            continue
        missing = ", ".join(r["missing_skills"][:5]) or "无"
        rec_short = r["recommendation"].replace("_", " ")
        print(f"{i:<4} {name:<12} {r['match_score']:<6} {r['match_grade']:<4} {rec_short:<22} {missing}")

        # 落盘 screening.json（供 Phase 3 与对比阶段消费）
        if args.out_dir:
            interview_id = f"{_slugify(name)}-{pos_slug}"
            out_dir = os.path.join(args.out_dir, interview_id)
            try:
                path = write_screening(dict(r), out_dir, interview_id=interview_id)
                written.append(path)
            except Exception as e:
                print(f"[WARN] 写入 {out_dir}/screening.json 失败: {e}")

    if written:
        print(f"\n已写入 {len(written)} 份 screening.json -> {args.out_dir}/<interview-id>/screening.json")

    if args.json:
        print("\n--- JSON ---")
        print(json.dumps([{"rank": i + 1, "name": n, **r}
                          for i, (n, r) in enumerate(ranked)],
                         ensure_ascii=False, indent=2))


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="简历-JD 匹配度引擎：技能/经验/领域/亮点四维匹配 + 分级 + 推荐"
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    # 单份评估
    p1 = sub.add_parser("match", help="单份简历匹配评估")
    p1.add_argument("--resume", required=True, help="简历文本文件路径")
    p1.add_argument("--jd", required=True, help="JD 文本文件路径")
    p1.add_argument("--name", help="候选人姓名")
    p1.add_argument("--position", help="岗位名称")
    p1.add_argument("--interview-id", help="面试 ID（写入 screening.json）")
    p1.add_argument("--out-dir", default=".", help="输出目录（默认当前目录）")
    p1.add_argument("--weights", help="自定义权重 skill,experience,domain,highlight，如 0.5,0.2,0.2,0.1")
    p1.add_argument("--json", action="store_true", help="同时输出完整 JSON")
    p1.set_defaults(func=cli_single)

    # 批量排序
    p2 = sub.add_parser("rank", help="批量简历筛选排序")
    p2.add_argument("--resume-dir", required=True, help="简历目录（.txt/.md 文件）")
    p2.add_argument("--jd", required=True, help="JD 文本文件路径")
    p2.add_argument("--position", help="岗位名称")
    p2.add_argument("--weights", help="自定义权重")
    p2.add_argument("--out-dir", default=None,
                    help="面试数据根目录（如 ./interviews）。指定后为每名候选人"
                         "写入 <out-dir>/<interview-id>/screening.json，供 Phase 3 出题"
                         "与多候选人对比使用；缺省只输出排序表")
    p2.add_argument("--position-slug", default=None,
                    help="岗位 slug（用于生成 interview-id），缺省由 --position 生成")
    p2.add_argument("--json", action="store_true")
    p2.set_defaults(func=cli_rank)

    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
