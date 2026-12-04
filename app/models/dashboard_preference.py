"""
AdminDashboardPreference Model — Persisted Widget Layout & Date Filters (Phase 10).
"""

from datetime import datetime, timezone
import json
from typing import Any

from app import db


def utc_now():
    """Return current UTC datetime."""
    return datetime.now(timezone.utc)


DEFAULT_WIDGET_ORDER = [
    "overview",
    "analytics",
    "insights",
    "health",
    "activity",
    "borrowing",
    "quick_actions",
]

WIDGET_LABELS = {
    "overview": "System Overview KPIs",
    "analytics": "Advanced Library Analytics",
    "insights": "Library Performance Insights",
    "health": "System Health Monitoring",
    "activity": "Recent Audit Activity",
    "borrowing": "Recent Borrowing Activity",
    "quick_actions": "Quick Actions",
}

ALLOWED_PRESETS = ("7d", "30d", "6m", "year")


class AdminDashboardPreference(db.Model):
    """Stores an Admin's customized dashboard widget order, visibility, and default filter."""

    __tablename__ = "admin_dashboard_preferences"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    default_date_preset = db.Column(db.String(20), nullable=False, default="6m")
    widget_order_json = db.Column(db.Text, nullable=False, default=lambda: json.dumps(DEFAULT_WIDGET_ORDER))
    hidden_widgets_json = db.Column(db.Text, nullable=False, default="[]")
    updated_at = db.Column(db.DateTime, default=utc_now, onupdate=utc_now, nullable=False)

    user = db.relationship(
        "User",
        backref=db.backref("dashboard_preference", uselist=False, cascade="all, delete-orphan"),
    )

    @property
    def widget_order(self) -> list[str]:
        """Return sanitized ordered widget IDs containing every valid widget exactly once."""
        try:
            raw = json.loads(self.widget_order_json or "[]")
        except (TypeError, ValueError):
            raw = []
        ordered = [w for w in raw if w in DEFAULT_WIDGET_ORDER]
        for w in DEFAULT_WIDGET_ORDER:
            if w not in ordered:
                ordered.append(w)
        return ordered

    @property
    def hidden_widgets(self) -> list[str]:
        """Return sanitized list of hidden widget IDs."""
        try:
            raw = json.loads(self.hidden_widgets_json or "[]")
        except (TypeError, ValueError):
            raw = []
        return [w for w in raw if w in DEFAULT_WIDGET_ORDER]

    def to_dict(self) -> dict[str, Any]:
        return {
            "default_date_preset": (
                self.default_date_preset if self.default_date_preset in ALLOWED_PRESETS else "6m"
            ),
            "widget_order": self.widget_order,
            "hidden_widgets": self.hidden_widgets,
            "widget_labels": WIDGET_LABELS,
        }

    @classmethod
    def get_or_create_for_admin(cls, user_id: int) -> "AdminDashboardPreference":
        pref = cls.query.filter_by(user_id=user_id).first()
        if pref is None:
            pref = cls(
                user_id=user_id,
                default_date_preset="6m",
                widget_order_json=json.dumps(DEFAULT_WIDGET_ORDER),
                hidden_widgets_json="[]",
            )
            db.session.add(pref)
            db.session.commit()
        return pref
