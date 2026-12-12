# 测试

在 backend 执行 .venv/Scripts/python.exe -m pytest -q。test_t1.py 使用可控结构化响应及临时数据库；test_adapter.py 测 SDK 异常；test_restart_process.py 真实关闭重启子进程；test_real_llm.py 需 RUN_REAL_LLM=1 且有有效配置才调用真实模型。evaluate_real.py 执行自建语义样例并记录待人工判分结果。serve_fixture.py 是明确启动的隔离浏览器测试入口，禁止当正式入口或模型验收。
