"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。"""
from __future__ import annotations

from app.routers import dashboard, delivery, resource

# delivery 的固定路径必须先于 /api/{module} 注册，否则会被动态模块名抢先匹配。
ROUTERS = [dashboard, delivery, resource]
