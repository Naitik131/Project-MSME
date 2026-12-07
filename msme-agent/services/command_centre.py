"""Home command centre: action-first view built from existing records."""
from actions import service as actions
from integrations import manager as integrations
from services import recommendations, tasks


def command_centre(workspace_id: int) -> dict:
    by_status = {s: actions.list_actions(workspace_id, status=s, limit=50)
                 for s in ("awaiting_approval", "approved", "proposed", "executing", "failed")}
    completed = actions.list_actions(workspace_id, status="completed", limit=100)

    alerts = []
    for rec in recommendations.list_recommendations(status="pending", priority="high", limit=10):
        alerts.append({"kind": "recommendation", "severity": "high", "title": rec["title"],
                       "detail": rec["description"], "link": "/insights"})
    for i in integrations.list_integrations(workspace_id):
        if i["status"] == "error" or (i["status"] == "connected" and i["last_sync_status"] == "failed"):
            alerts.append({"kind": "integration", "severity": "high",
                           "title": f"{i['display_name']} needs attention",
                           "detail": i["last_error"], "link": "/integrations"})
    overdue = tasks.task_counts()["overdue_tasks"]
    if overdue:
        alerts.append({"kind": "tasks", "severity": "medium",
                       "title": f"{overdue} overdue task{'s' if overdue != 1 else ''}",
                       "detail": None, "link": "/tasks?view=overdue"})

    return {
        "awaiting_approval": by_status["awaiting_approval"],
        # Approved by the owner, or proposed actions that need no approval.
        "ready_to_execute": by_status["approved"] + [a for a in by_status["proposed"] if not a["requires_approval"]],
        "executing": by_status["executing"],
        "failed": by_status["failed"],
        "recent_autonomous": [a for a in completed if a["autonomous"]][:10],
        "alerts": alerts,
    }
