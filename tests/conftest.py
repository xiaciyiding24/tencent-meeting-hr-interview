# -*- coding: utf-8 -*-
"""pytest 配置：
1. 将 scripts/ 加入 sys.path 以便导入 interview_scoring
2. 禁用 .pyc 生成（避免上传/打包时混入二进制）
3. 测试 session 结束后自动清理 .pyc + .pytest_cache
"""
import os
import shutil
import sys
from pathlib import Path

# 1. 禁用 .pyc 生成
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")

# 2. sys.path
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))


# 3. 测试 session 结束后清理（pytest 8+ 用 sessionfinish）
def pytest_sessionfinish(session, exitstatus):
    """每个 pytest 会话结束自动清理"""
    project_root = Path(__file__).resolve().parent.parent
    # 清理 .pyc
    for pyc in project_root.rglob("*.pyc"):
        try:
            pyc.unlink()
        except OSError:
            pass
    # 清理 __pycache__ 空目录
    for cache_dir in sorted(project_root.rglob("__pycache__"), reverse=True):
        try:
            if cache_dir.is_dir() and not any(cache_dir.iterdir()):
                cache_dir.rmdir()
        except OSError:
            pass
    # 清理 .pytest_cache
    for pytest_cache in project_root.rglob(".pytest_cache"):
        try:
            shutil.rmtree(pytest_cache)
        except OSError:
            pass
