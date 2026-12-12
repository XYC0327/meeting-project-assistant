# 后端分层

main.py 装配及异常处理；api/minutes.py 为请求入口；schemas/minutes.py 为契约；services/minutes.py 为版本、证据和导出；services/llm 为真实模型适配与版本化 Prompt；models/meeting.py 为四张 t1_ 表；db/session.py 为数据库连接；core 为配置、错误与日志。保留 GET /api/v1/time。具体接口见 /docs，完整说明见根 README。
