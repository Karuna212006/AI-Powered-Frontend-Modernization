from fastapi import APIRouter

from app.modules.analytics.router import router as analytics_router
from app.modules.audit.router import router as audit_router
from app.modules.auth.router import router as auth_router
from app.modules.organizations.router import router as organizations_router
from app.modules.organizations.teams_router import router as teams_router
from app.modules.projects.router import router as projects_router

api_v1_router = APIRouter()
api_v1_router.include_router(auth_router)
api_v1_router.include_router(organizations_router)
api_v1_router.include_router(teams_router)
api_v1_router.include_router(projects_router)
api_v1_router.include_router(analytics_router)
api_v1_router.include_router(audit_router)
