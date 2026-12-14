# -*- coding: utf-8 -*-
"""resume_matcher 简历-JD 匹配度引擎测试（tencent-meeting-hr-interview skill v2.0）。

覆盖：技能/经验/领域/亮点四维匹配、分级、推荐结论、批量排序、权重校验、
JD/简历缺失降级、原子写、CLI 冒烟。
"""
import json
import os

import pytest

import resume_matcher as m


# ---------------------------------------------------------------------------
# 样例数据
# ---------------------------------------------------------------------------

JD_JAVA = """
Java 后端工程师（中级）
岗位职责：
1. 负责订单系统后端开发，参与微服务架构设计与优化
2. 高并发场景下的接口设计与性能调优
3. 主导核心模块重构

任职要求：
- 精通 Java、Spring Boot、MyBatis
- 熟悉 MySQL、Redis，了解 Kafka
- 3 年以上后端开发经验，有微服务实战经验
- 熟悉分布式架构、消息队列
- 有电商领域经验优先
"""

RESUME_STRONG = """
张三 | Java 后端开发工程师
联系方式：zhangsan@example.com

工作经历：
2019.06 - 至今  XX公司  高级 Java 工程师
2017.07 - 2019.05  YY公司  Java 工程师

技能清单：
- 精通 Java、Spring Boot、MyBatis、MySQL、Redis
- 熟悉 Kafka、RabbitMQ 消息队列
- 熟悉 Spring Cloud 微服务架构
- 熟悉 Docker、Kubernetes

项目经验：
- 订单系统重构（主导）：日单量从 50 万提升到 500 万，QPS 峰值 3 万，
  采用分库分表 + 双写迁移方案，性能提升 40%
- 支付网关：高可用架构，SLA 99.99%，对接多家支付渠道

教育：XX大学 计算机科学 本科
"""

RESUME_WEAK = """
李四 | 前端开发

工作经历：
2021.06 - 至今  某公司 前端

技能：
- HTML、CSS、JavaScript
- Vue.js 框架
- 了解 React

项目：企业官网搭建
"""


# ---------------------------------------------------------------------------
# 1. 文本预处理
# ---------------------------------------------------------------------------

class TestNormalize:
    def test_lowercase(self):
        assert m.normalize_text("Java Spring") == "java spring"

    def test_fullwidth_to_halfwidth(self):
        assert m.normalize_text("Ｊａｖａ") == "java"


# ---------------------------------------------------------------------------
# 2. 技能提取
# ---------------------------------------------------------------------------

class TestExtractSkills:
    def test_extract_java_stack(self):
        skills = m.extract_skills_from_text(RESUME_STRONG)
        assert "Java" in skills
        assert "MySQL" in skills
        assert "Redis" in skills
        assert "Kafka" in skills
        assert "微服务" in skills

    def test_extract_from_jd(self):
        skills = m.extract_skills_from_text(JD_JAVA)
        assert "Java" in skills
        assert "微服务" in skills

    def test_extract_empty_text(self):
        assert m.extract_skills_from_text("") == set()

    def test_word_boundary_no_false_positive(self):
        """英文技能词加词边界，避免 es 命中 yes 这类误匹配。"""
        # "yes" 不应触发 "es"（Elasticsearch 简称）
        skills = m.extract_skills_from_text("I have experience yes")
        assert "Elasticsearch" not in skills


# ---------------------------------------------------------------------------
# 3. 经验年限提取
# ---------------------------------------------------------------------------

class TestExtractYears:
    def test_extract_years_range(self):
        assert m.extract_years("3-5年经验") == 5
        assert m.extract_years("3~5 年") == 5

    def test_extract_years_above(self):
        assert m.extract_years("5年以上") == 5

    def test_extract_years_plain(self):
        assert m.extract_years("5年经验") == 5

    def test_extract_years_none(self):
        assert m.extract_years("无明确年限") == 0


class TestInferResumeYears:
    def test_infer_from_explicit(self):
        years = m.infer_resume_years("我有 5 年工作经验")
        assert years == 5

    def test_infer_from_segments(self):
        """无明确年限时，从经历段数粗估。"""
        text = "2019.06-2022.08 A公司\n2022.09-至今 B公司"
        years = m.infer_resume_years(text)
        assert years >= 2  # 至少 2 段


# ---------------------------------------------------------------------------
# 4. 领域匹配
# ---------------------------------------------------------------------------

class TestDomainMatch:
    def test_extract_domain(self):
        domains = m.extract_domain_keywords("电商订单系统，支付交易")
        assert "电商" in domains
        assert "金融" not in domains

    def test_extract_empty(self):
        assert m.extract_domain_keywords("") == set()


# ---------------------------------------------------------------------------
# 5. 匹配度计算核心
# ---------------------------------------------------------------------------

class TestMatchResume:
    def test_strong_resume_high_score(self):
        r = m.match_resume(RESUME_STRONG, JD_JAVA)
        assert r["match_score"] >= 70  # 强简历应 >= B
        assert r["match_grade"].startswith(("A", "B"))
        assert r["recommendation"] == "recommend_interview"
        assert "Java" in r["matched_skills"]
        assert "MySQL" in r["matched_skills"]

    def test_weak_resume_low_score(self):
        r = m.match_resume(RESUME_WEAK, JD_JAVA)
        assert r["match_score"] < 60
        assert r["recommendation"] != "recommend_interview"
        # Java 应在缺失
        assert "Java" in r["missing_skills"]
        # HTML 应在命中但不属于 JD 要求
        assert "HTML/CSS" in r["resume_extracted"]["skills"]

    def test_missing_skills_computed(self):
        r = m.match_resume(RESUME_STRONG, JD_JAVA)
        # 强简历命中大部分，但 Kafka 可能仍标记（简历"熟悉"应命中）
        assert isinstance(r["missing_skills"], list)

    def test_experience_gap_when_short(self):
        r = m.match_resume("应届生，无经验，会用 Java", JD_JAVA)
        # JD 要求 3 年，简历无年限
        assert r["experience_gap"] is not None
        assert "3 年" in r["experience_gap"]

    def test_experience_no_gap_when_meeting(self):
        r = m.match_resume(RESUME_STRONG, JD_JAVA)
        # 简历体现年限达标
        assert r["experience_gap"] is None or "差" not in (r["experience_gap"] or "")

    def test_highlights_with_quant(self):
        r = m.match_resume(RESUME_STRONG, JD_JAVA)
        # 简历有 "提升 40%""50 万" 等量化，应在亮点
        assert any("量化" in h for h in r["highlights"])

    def test_component_scores_in_range(self):
        r = m.match_resume(RESUME_STRONG, JD_JAVA)
        for k in ("skill", "experience", "domain", "highlight"):
            assert 0 <= r["component_scores"][k] <= 100

    def test_score_capped_at_100(self):
        # 极强简历也不超过 100
        r = m.match_resume(RESUME_STRONG * 3, JD_JAVA)
        assert r["match_score"] <= 100


# ---------------------------------------------------------------------------
# 6. 分级与推荐
# ---------------------------------------------------------------------------

class TestGradeAndRecommend:
    def test_grade_a(self):
        assert m.grade_with_suffix(90) == "A"
        assert m.grade_with_suffix(85) == "A"

    def test_grade_b_plus(self):
        assert m.grade_with_suffix(78) == "B+"
        assert m.grade_with_suffix(75) == "B+"

    def test_grade_b_plain(self):
        assert m.grade_with_suffix(72) == "B"
        assert m.grade_with_suffix(70) == "B"

    def test_grade_c(self):
        assert m.grade_with_suffix(60) == "C+"
        assert m.grade_with_suffix(55) == "C"

    def test_grade_d(self):
        assert m.grade_with_suffix(40) == "D"
        assert m.grade_with_suffix(50) == "D+"

    def test_recommend_mapping(self):
        assert m.recommend_for_grade("A") == "recommend_interview"
        assert m.recommend_for_grade("B+") == "recommend_interview"
        assert m.recommend_for_grade("C") == "borderline"
        assert m.recommend_for_grade("D") == "not_recommended"


# ---------------------------------------------------------------------------
# 7. 权重与降级
# ---------------------------------------------------------------------------

class TestWeightsAndFallback:
    def test_custom_weights_change_score(self):
        r_default = m.match_resume(RESUME_STRONG, JD_JAVA)
        # 极端权重：只看技能
        w_skill_only = {"skill": 1.0, "experience": 0.0, "domain": 0.0, "highlight": 0.0}
        r_skill = m.match_resume(RESUME_STRONG, JD_JAVA, weights=w_skill_only)
        # 两个分数应该不同（除非技能恰好满分）
        assert r_skill["match_score"] != r_default["match_score"] or r_default["match_score"] == 100

    def test_invalid_weights_rejected(self):
        bad = {"skill": 0.5, "experience": 0.5, "domain": 0.5, "highlight": 0.5}
        with pytest.raises(ValueError, match="权重"):
            m.match_resume(RESUME_STRONG, JD_JAVA, weights=bad)

    def test_empty_jd_neutral_score(self):
        """JD 无任何关键词时，技能/领域维度给中性分，不报错。"""
        r = m.match_resume(RESUME_STRONG, "")
        assert r["match_score"] >= 0
        assert r["component_scores"]["skill"] == 60  # 中性

    def test_empty_resume(self):
        r = m.match_resume("", JD_JAVA)
        assert r["match_score"] < 55
        assert r["recommendation"] == "not_recommended"


# ---------------------------------------------------------------------------
# 8. 文件 IO
# ---------------------------------------------------------------------------

class TestFileIO:
    def test_write_screening(self, tmp_path):
        result = m.match_resume(RESUME_STRONG, JD_JAVA)
        out = m.write_screening(result, str(tmp_path), interview_id="test-001")
        assert os.path.exists(out)
        with open(out, "r", encoding="utf-8") as f:
            data = json.load(f)
        assert data["interview_id"] == "test-001"
        assert "analyzed_at" in data
        assert "+08:00" in data["analyzed_at"]

    def test_atomic_write_creates_dir(self, tmp_path):
        """输出目录不存在时自动创建。"""
        nested = str(tmp_path / "a" / "b")
        result = m.match_resume(RESUME_STRONG, JD_JAVA)
        out = m.write_screening(result, nested)
        assert os.path.exists(out)


# ---------------------------------------------------------------------------
# 9. 批量排序
# ---------------------------------------------------------------------------

class TestRankCandidates:
    def test_rank_ordering(self):
        ranked = m.rank_candidates(
            {"张三": RESUME_STRONG, "李四": RESUME_WEAK},
            JD_JAVA,
        )
        assert len(ranked) == 2
        # 强简历应排第一
        assert ranked[0][0] == "张三"
        assert ranked[0][1]["match_score"] > ranked[1][1]["match_score"]

    def test_rank_handles_empty_text(self):
        """空/None 简历降级为低分，不影响其他人排序。"""
        ranked = m.rank_candidates(
            {"张三": RESUME_STRONG, "空简历": ""},
            JD_JAVA,
        )
        assert len(ranked) == 2
        # 强简历排前面
        assert ranked[0][0] == "张三"
        # 空简历得低分
        assert ranked[1][1]["match_score"] < ranked[0][1]["match_score"]

    def test_rank_error_isolated(self):
        """单个候选人异常被捕获，不影响其他人。"""
        ranked = m.rank_candidates(
            {"张三": RESUME_STRONG, "坏简历": None},
            JD_JAVA,
        )
        assert len(ranked) == 2
        # 正常的排前面
        assert ranked[0][0] == "张三"
        assert ranked[0][1]["match_score"] > 0


# ---------------------------------------------------------------------------
# 10. CLI 冒烟
# ---------------------------------------------------------------------------

class TestCLI:
    def test_cli_match(self, tmp_path, capsys):
        resume_path = str(tmp_path / "resume.txt")
        jd_path = str(tmp_path / "jd.txt")
        with open(resume_path, "w", encoding="utf-8") as f:
            f.write(RESUME_STRONG)
        with open(jd_path, "w", encoding="utf-8") as f:
            f.write(JD_JAVA)

        m.main(["match", "--resume", resume_path, "--jd", jd_path,
                "--name", "张三", "--position", "Java后端", "--out-dir", str(tmp_path)])
        captured = capsys.readouterr()
        assert "匹配结果" in captured.out
        assert "张三" in captured.out
        assert os.path.exists(str(tmp_path / "screening.json"))

    def test_cli_rank(self, tmp_path, capsys):
        # 准备目录
        rdir = str(tmp_path / "resumes")
        os.makedirs(rdir)
        with open(os.path.join(rdir, "张三.txt"), "w", encoding="utf-8") as f:
            f.write(RESUME_STRONG)
        with open(os.path.join(rdir, "李四.txt"), "w", encoding="utf-8") as f:
            f.write(RESUME_WEAK)
        jd_path = str(tmp_path / "jd.txt")
        with open(jd_path, "w", encoding="utf-8") as f:
            f.write(JD_JAVA)

        m.main(["rank", "--resume-dir", rdir, "--jd", jd_path, "--position", "Java后端"])
        captured = capsys.readouterr()
        assert "批量筛选" in captured.out
        assert "张三" in captured.out
        assert "李四" in captured.out

    def test_cli_rank_with_out_dir_writes_screening(self, tmp_path, capsys):
        """指定 --out-dir 时为每名候选人落盘 screening.json（供 Phase 3 与对比阶段消费）。"""
        rdir = str(tmp_path / "resumes")
        os.makedirs(rdir)
        with open(os.path.join(rdir, "张三.txt"), "w", encoding="utf-8") as f:
            f.write(RESUME_STRONG)
        with open(os.path.join(rdir, "李四.txt"), "w", encoding="utf-8") as f:
            f.write(RESUME_WEAK)
        jd_path = str(tmp_path / "jd.txt")
        with open(jd_path, "w", encoding="utf-8") as f:
            f.write(JD_JAVA)
        idir = str(tmp_path / "interviews")

        m.main(["rank", "--resume-dir", rdir, "--jd", jd_path,
                "--position", "Java后端", "--out-dir", idir])
        captured = capsys.readouterr()
        assert "screening.json" in captured.out

        for name in ("张三", "李四"):
            p = os.path.join(idir, f"{name}-java后端", "screening.json")
            assert os.path.exists(p), f"缺少 {p}"
            with open(p, encoding="utf-8") as f:
                data = json.load(f)
            assert data["candidate_name"] == name
            assert "match_score" in data
            assert data["interview_id"] == f"{name}-java后端"
