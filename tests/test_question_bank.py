# -*- coding: utf-8 -*-
"""question_bank 面试题库管理测试（tencent-meeting-hr-interview skill v2.0）。

覆盖：题库读写、qid 分配、增删改查、检索过滤、批量导入、统计、导出、usage 计数、
avg_score 回填、校验异常、空题库降级。
"""
import json

import pytest

import question_bank as m


# ---------------------------------------------------------------------------
# 辅助构造
# ---------------------------------------------------------------------------

def sample_question(qid="QB-0001", dimension="professional", question=None, **kw):
    """造一道最小可用题目。"""
    base = {
        "qid": qid,
        "dimension": dimension,
        "position_tags": ["Java后端"],
        "level_tags": ["中级"],
        "difficulty": 3,
        "type": "项目追问",
        "question": question or f"题目内容 {qid}",
        "reference_points": "参考要点",
        "evaluation_anchors": {"5": "优秀", "4": "良好", "3": "合格",
                               "2": "偏弱", "1": "不合格"},
        "usage_count": 0,
        "avg_score": None,
        "created_at": "2026-08-11T10:00:00+08:00",
        "source": "test",
    }
    base.update(kw)
    return base


def build_bank(n=3, dim="professional", pos="Java后端", level="中级"):
    """造一个含 n 道题的题库。"""
    qs = [sample_question(qid=f"QB-{i+1:04d}", dimension=dim,
                          position_tags=[pos], level_tags=[level],
                          usage_count=i)  # usage 递增便于排序断言
          for i in range(n)]
    return {"version": "1.0", "questions": qs, "stats": m.compute_stats(qs)}


# ---------------------------------------------------------------------------
# 1. 题库读写
# ---------------------------------------------------------------------------

class TestLoadSaveBank:
    def test_load_missing_returns_empty(self, tmp_path):
        path = str(tmp_path / "noexist.json")
        bank = m.load_bank(path)
        assert bank["questions"] == []
        assert bank["version"] == "1.0"
        # 不应创建文件
        import os
        assert not os.path.exists(path)

    def test_save_then_load_roundtrip(self, tmp_path):
        path = str(tmp_path / "bank.json")
        bank = build_bank(2)
        m.save_bank(bank, path)
        loaded = m.load_bank(path)
        assert len(loaded["questions"]) == 2
        assert loaded["questions"][0]["qid"] == "QB-0001"
        assert loaded["questions"][1]["qid"] == "QB-0002"

    def test_save_computes_stats(self, tmp_path):
        path = str(tmp_path / "bank.json")
        bank = build_bank(3)
        bank["stats"] = {}  # 故意清空，save 应重算
        m.save_bank(bank, path)
        loaded = m.load_bank(path)
        assert loaded["stats"]["total"] == 3
        assert loaded["stats"]["by_dimension"]["professional"] == 3
        assert loaded["stats"]["by_position"]["Java后端"] == 3

    def test_load_tolerates_partial_structure(self, tmp_path):
        """题库 JSON 缺 questions/version/stats 字段时自动补全。"""
        path = str(tmp_path / "partial.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"some_other_field": 1}, f)
        bank = m.load_bank(path)
        assert bank["questions"] == []
        assert bank["version"] == "1.0"


# ---------------------------------------------------------------------------
# 2. qid 分配
# ---------------------------------------------------------------------------

class TestQidAllocation:
    def test_next_qid_empty_bank(self):
        assert m.next_qid([]) == "QB-0001"

    def test_next_qid_increments(self):
        qs = [sample_question(qid="QB-0005"), sample_question(qid="QB-0003")]
        assert m.next_qid(qs) == "QB-0006"

    def test_next_qid_ignores_malformed(self):
        qs = [sample_question(qid="QB-0010"), {"qid": "bad-format"},
              {"no_qid": True}]
        assert m.next_qid(qs) == "QB-0011"


# ---------------------------------------------------------------------------
# 3. 校验
# ---------------------------------------------------------------------------

class TestValidation:
    def test_validate_dimension_ok(self):
        for d in m.DIMENSIONS:
            assert m._validate_dimension(d) == d

    def test_validate_dimension_invalid(self):
        with pytest.raises(ValueError, match="未知维度"):
            m._validate_dimension("leadership")

    def test_validate_difficulty_default(self):
        assert m._validate_difficulty(None) == 3

    def test_validate_difficulty_range(self):
        with pytest.raises(ValueError, match="1-5"):
            m._validate_difficulty(6)
        with pytest.raises(ValueError, match="1-5"):
            m._validate_difficulty(0)

    def test_validate_difficulty_type(self):
        with pytest.raises(ValueError, match="必须是数字"):
            m._validate_difficulty("3")
        with pytest.raises(ValueError, match="必须是数字"):
            m._validate_difficulty(True)  # bool 应被拒绝

    def test_normalize_tags_string(self):
        assert m._normalize_tags("Java后端,Python, Go ") == ["Java后端", "Python", "Go"]

    def test_normalize_tags_chinese_sep(self):
        """支持中文逗号/分号分隔。"""
        assert m._normalize_tags("Java，后端；Python") == ["Java", "后端", "Python"]

    def test_normalize_tags_list_dedup(self):
        assert m._normalize_tags(["Java", " Java ", "Python"]) == ["Java", "Python"]

    def test_normalize_tags_none(self):
        assert m._normalize_tags(None) == []


# ---------------------------------------------------------------------------
# 4. 增删改查
# ---------------------------------------------------------------------------

class TestAddQuestion:
    def test_add_returns_entry_with_qid(self):
        bank = m.load_bank()
        entry = m.add_question(bank, "新题目内容", "professional",
                               position_tags="Java后端", level_tags="中级")
        assert entry["qid"] == "QB-0001"
        assert entry["question"] == "新题目内容"
        assert entry["usage_count"] == 0
        assert entry["position_tags"] == ["Java后端"]
        assert bank["questions"][-1] is entry

    def test_add_validates_dimension(self):
        bank = m.load_bank()
        with pytest.raises(ValueError, match="未知维度"):
            m.add_question(bank, "x", "bad_dim")

    def test_add_rejects_empty_question(self):
        bank = m.load_bank()
        with pytest.raises(ValueError, match="非空字符串"):
            m.add_question(bank, "", "professional")
        with pytest.raises(ValueError, match="非空字符串"):
            m.add_question(bank, None, "professional")

    def test_add_assigns_timestamp(self):
        bank = m.load_bank()
        entry = m.add_question(bank, "题目", "communication")
        assert "+08:00" in entry["created_at"]


class TestRemoveAndFind:
    def test_find_by_qid_hit(self):
        bank = build_bank(2)
        assert m.find_by_qid(bank, "QB-0002")["qid"] == "QB-0002"

    def test_find_by_qid_miss(self):
        bank = build_bank(2)
        assert m.find_by_qid(bank, "QB-9999") is None

    def test_remove_success(self):
        bank = build_bank(3)
        assert m.remove_question(bank, "QB-0002") is True
        assert len(bank["questions"]) == 2
        assert m.find_by_qid(bank, "QB-0002") is None

    def test_remove_miss_returns_false(self):
        bank = build_bank(2)
        assert m.remove_question(bank, "QB-9999") is False
        assert len(bank["questions"]) == 2


# ---------------------------------------------------------------------------
# 5. 检索
# ---------------------------------------------------------------------------

class TestSearch:
    def test_search_by_position_substring(self):
        """岗位匹配是子串匹配，大小写不敏感。"""
        bank = m.load_bank()
        bank["questions"] = [
            sample_question(qid="QB-0001", position_tags=["Java后端"]),
            sample_question(qid="QB-0002", position_tags=["java backend"]),
            sample_question(qid="QB-0003", position_tags=["Python后端"]),
        ]
        # 全词命中
        r = m.search_questions(bank, position="Java后端")
        assert len(r) == 1
        # 子串命中（Java 命中前两道）
        r = m.search_questions(bank, position="Java")
        assert len(r) == 2
        # 大小写不敏感（JAVA 命中前两道）
        r = m.search_questions(bank, position="JAVA")
        assert len(r) == 2
        # 不命中的岗位
        r = m.search_questions(bank, position="Go")
        assert len(r) == 0

    def test_search_by_dimension(self):
        bank = build_bank(2, dim="professional")
        bank["questions"].append(sample_question(qid="QB-9999", dimension="communication"))
        r = m.search_questions(bank, dimension="professional")
        assert len(r) == 2
        r = m.search_questions(bank, dimension="communication")
        assert len(r) == 1

    def test_search_level_matches_empty_tags_as_universal(self):
        """level_tags 为空视为通用题，匹配任意级别。"""
        bank = m.load_bank()
        bank["questions"] = [sample_question(qid="QB-0001", level_tags=[])]
        r = m.search_questions(bank, level="高级")
        assert len(r) == 1

    def test_search_level_strict_when_tags_present(self):
        bank = m.load_bank()
        bank["questions"] = [sample_question(qid="QB-0001", level_tags=["中级"])]
        r = m.search_questions(bank, level="高级")
        assert len(r) == 0

    def test_search_difficulty_max(self):
        bank = m.load_bank()
        bank["questions"] = [
            sample_question(qid="QB-0001", difficulty=2),
            sample_question(qid="QB-0002", difficulty=4),
            sample_question(qid="QB-0003", difficulty=5),
        ]
        r = m.search_questions(bank, difficulty_max=4)
        assert len(r) == 2
        assert all(q["difficulty"] <= 4 for q in r)

    def test_search_sorted_by_usage_desc(self):
        """高频题优先，usage 相同按 qid 升序。"""
        bank = m.load_bank()
        bank["questions"] = [
            sample_question(qid="QB-0001", usage_count=1),
            sample_question(qid="QB-0002", usage_count=5),
            sample_question(qid="QB-0003", usage_count=5),
        ]
        r = m.search_questions(bank)
        assert [q["qid"] for q in r] == ["QB-0002", "QB-0003", "QB-0001"]

    def test_search_limit(self):
        bank = build_bank(5)
        r = m.search_questions(bank, limit=2)
        assert len(r) == 2

    def test_search_combined_filters(self):
        bank = m.load_bank()
        bank["questions"] = [
            sample_question(qid="QB-0001", dimension="professional",
                            position_tags=["Java后端"], level_tags=["中级"], difficulty=3),
            sample_question(qid="QB-0002", dimension="professional",
                            position_tags=["前端"], level_tags=["中级"], difficulty=3),
            sample_question(qid="QB-0003", dimension="communication",
                            position_tags=["Java后端"], level_tags=["中级"], difficulty=3),
        ]
        r = m.search_questions(bank, position="Java后端", dimension="professional")
        assert len(r) == 1
        assert r[0]["qid"] == "QB-0001"


# ---------------------------------------------------------------------------
# 6. usage 与 avg_score
# ---------------------------------------------------------------------------

class TestUsageAndAvgScore:
    def test_bump_usage_string(self):
        bank = build_bank(3)
        hit = m.bump_usage(bank, "QB-0001,QB-0003")
        assert hit == ["QB-0001", "QB-0003"]
        assert m.find_by_qid(bank, "QB-0001")["usage_count"] == 1
        assert m.find_by_qid(bank, "QB-0002")["usage_count"] == 1  # 初始
        assert m.find_by_qid(bank, "QB-0003")["usage_count"] == 3  # 初始2+1

    def test_bump_usage_list(self):
        bank = build_bank(2)
        hit = m.bump_usage(bank, ["QB-0001"])
        assert hit == ["QB-0001"]

    def test_bump_usage_ignores_unknown(self):
        bank = build_bank(2)
        hit = m.bump_usage(bank, "QB-0001,QB-9999")
        assert hit == ["QB-0001"]

    def test_update_avg_score_first_time(self):
        bank = build_bank(1)
        ok = m.update_avg_score(bank, "QB-0001", 4.0)
        assert ok is True
        assert m.find_by_qid(bank, "QB-0001")["avg_score"] == 4.0

    def test_update_avg_score_cumulative(self):
        bank = build_bank(1)
        q = m.find_by_qid(bank, "QB-0001")
        q["usage_count"] = 3  # 模拟已用 3 次
        m.update_avg_score(bank, "QB-0001", 3.0)
        # 第一次 avg 设为 3.0；再调一次走累积
        m.update_avg_score(bank, "QB-0001", 4.0)
        # 累积：3.0 * 2 + 4.0 / 3 = 3.33
        assert m.find_by_qid(bank, "QB-0001")["avg_score"] == pytest.approx(3.33, abs=0.01)

    def test_update_avg_score_miss(self):
        bank = build_bank(1)
        assert m.update_avg_score(bank, "QB-9999", 4.0) is False


# ---------------------------------------------------------------------------
# 7. 批量导入
# ---------------------------------------------------------------------------

class TestImportFromQuestions:
    def _phase3_json(self, questions):
        return {
            "interview_id": "zhangsan-java",
            "questions": questions,
            "position": {"title": "Java 后端", "level": "中级"},
        }

    def test_import_new_questions(self, tmp_path):
        path = str(tmp_path / "q.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self._phase3_json([
                {"question": "题A", "dimension": "professional",
                 "reference_points": "要点A", "evaluation_anchors": {"5": "x"},
                 "type": "项目追问"},
                {"question": "题B", "dimension": "communication"},
            ]), f)
        bank = m.load_bank()
        n = m.import_from_questions_json(bank, path, position="Java后端", level="中级")
        assert n == 2
        assert len(bank["questions"]) == 2
        assert bank["questions"][0]["position_tags"] == ["Java后端"]
        assert bank["questions"][0]["level_tags"] == ["中级"]
        assert bank["questions"][0]["source"] == "zhangsan-java"

    def test_import_skips_duplicate_text(self, tmp_path):
        path = str(tmp_path / "q.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self._phase3_json([
                {"question": "重复题", "dimension": "professional"},
                {"question": "新题", "dimension": "communication"},
            ]), f)
        bank = m.load_bank()
        bank["questions"] = [sample_question(question="重复题")]
        n = m.import_from_questions_json(bank, path)
        assert n == 1
        assert len(bank["questions"]) == 2

    def test_import_skips_empty_question(self, tmp_path):
        path = str(tmp_path / "q.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self._phase3_json([
                {"question": "", "dimension": "professional"},
                {"question": "   ", "dimension": "professional"},
            ]), f)
        bank = m.load_bank()
        n = m.import_from_questions_json(bank, path)
        assert n == 0


# ---------------------------------------------------------------------------
# 8. 统计与导出
# ---------------------------------------------------------------------------

class TestStatsAndExport:
    def test_compute_stats(self):
        qs = [
            sample_question(dimension="professional", position_tags=["Java后端"]),
            sample_question(dimension="professional", position_tags=["Java后端", "后端"]),
            sample_question(dimension="communication", position_tags=["前端"]),
        ]
        stats = m.compute_stats(qs)
        assert stats["total"] == 3
        assert stats["by_dimension"]["professional"] == 2
        assert stats["by_dimension"]["communication"] == 1
        assert stats["by_position"]["Java后端"] == 2
        assert stats["by_position"]["后端"] == 1
        assert stats["by_position"]["前端"] == 1

    def test_export_all(self, tmp_path):
        bank = build_bank(2)
        out = str(tmp_path / "out.json")
        path, n = m.export_bank(bank, out_path=out)
        assert n == 2
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        assert len(data["questions"]) == 2

    def test_export_filtered_by_position(self, tmp_path):
        bank = m.load_bank()
        bank["questions"] = [
            sample_question(qid="QB-0001", position_tags=["Java后端"]),
            sample_question(qid="QB-0002", position_tags=["前端"]),
        ]
        out = str(tmp_path / "out.json")
        path, n = m.export_bank(bank, position="Java", out_path=out)
        assert n == 1


# ---------------------------------------------------------------------------
# 9. CLI 冒烟测试
# ---------------------------------------------------------------------------

class TestCLI:
    def test_cli_add_then_search(self, tmp_path, capsys):
        bank_path = str(tmp_path / "bank.json")
        # add
        m.main(["--bank", bank_path, "add",
                "--question", "讲解分库分表",
                "--dimension", "professional",
                "--position", "Java后端",
                "--level", "中级,高级",
                "--difficulty", "4"])
        capsys.readouterr()  # 清空
        # stats
        m.main(["--bank", bank_path, "stats"])
        captured = capsys.readouterr()
        assert "共 1 题" in captured.out
        assert "professional: 1" in captured.out
        # search
        m.main(["--bank", bank_path, "search", "--position", "Java"])
        captured = capsys.readouterr()
        assert "讲解分库分表" in captured.out

    def test_cli_bump_usage(self, tmp_path, capsys):
        bank_path = str(tmp_path / "bank.json")
        m.main(["--bank", bank_path, "add", "--question", "题1", "--dimension", "professional"])
        m.main(["--bank", bank_path, "bump-usage", "--qids", "QB-0001"])
        bank = m.load_bank(bank_path)
        assert bank["questions"][0]["usage_count"] == 1
