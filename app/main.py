from fastapi import FastAPI

from app.api.routes.activities import router as activities_router
from app.api.routes.auth import router as auth_router
from app.api.routes.analytics import router as analytics_router
from app.api.routes.catalog import router as catalog_router
from app.api.routes.interests import router as interests_router
from app.api.routes.recommendations import router as recommendations_router
from app.api.routes.saved_activities import router as saved_activities_router

app = FastAPI(
    title="Activity App API",
    description="Backend API for the activity tracking application.",
    version="0.2.0",
)

app.include_router(auth_router)
app.include_router(activities_router)
app.include_router(catalog_router)
app.include_router(analytics_router)
app.include_router(interests_router)
app.include_router(recommendations_router)
app.include_router(saved_activities_router)


@app.get("/")
def read_root() -> dict[str, str]:
    return {"message": "Activity App API is running."}


@app.get("/health")
def health_check() -> dict[str, str]:
    return {"status": "ok"}
