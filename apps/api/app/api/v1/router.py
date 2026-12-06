from fastapi import APIRouter

from app.modules.analytics.router import router as analytics_router
from app.modules.audit.router import router as audit_router
from app.modules.auth.router import router as auth_router
from app.modules.figma.router import router as figma_router
from app.modules.integrations.router import router as github_integrations_router
from app.modules.integrations.router import webhooks_router
from app.modules.mcp.router import router as mcp_router
from app.modules.organizations.router import router as organizations_router
from app.modules.organizations.teams_router import router as teams_router
from app.modules.projects.router import router as projects_router
from app.modules.pull_requests.router import router as pull_requests_router
from app.modules.repo_intel.router import router as components_router
from app.modules.repositories.router import router as repositories_router
from app.modules.requirements.router import router as requirements_router
from app.modules.testing.router import router as tests_router
from app.modules.transformation.router import router as transformations_router
from app.modules.transformation.router import security_router
from app.modules.visual.router import artifacts_router
from app.modules.visual.router import router as comparisons_router

api_v1_router = APIRouter()
api_v1_router.include_router(auth_router)
api_v1_router.include_router(organizations_router)
api_v1_router.include_router(teams_router)
api_v1_router.include_router(projects_router)
api_v1_router.include_router(github_integrations_router)
api_v1_router.include_router(repositories_router)
api_v1_router.include_router(components_router)
api_v1_router.include_router(figma_router)
api_v1_router.include_router(requirements_router)
api_v1_router.include_router(transformations_router)
api_v1_router.include_router(tests_router)
api_v1_router.include_router(comparisons_router)
api_v1_router.include_router(pull_requests_router)
api_v1_router.include_router(artifacts_router)
api_v1_router.include_router(security_router)
api_v1_router.include_router(mcp_router)
api_v1_router.include_router(analytics_router)
api_v1_router.include_router(audit_router)
api_v1_router.include_router(webhooks_router)
