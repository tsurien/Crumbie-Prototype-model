"""Import every domain `models.py` here so Alembic autogenerate sees all tables.

Add one line per domain when its models are created, e.g.:
    from app.activities import models as activities_models  # noqa: F401
from app.ai_usage import models as ai_usage_models  # noqa: F401
from app.auth import models as auth_models  # noqa: F401
"""

from app.activities import models as activities_models  # noqa: F401
from app.ai_usage import models as ai_usage_models  # noqa: F401
from app.auth import models as auth_models  # noqa: F401
from app.care import models as care_models  # noqa: F401
from app.chat import models as chat_models  # noqa: F401
from app.core import idempotency  # noqa: F401
from app.core.models import Base
from app.diaries import models as diary_models  # noqa: F401
from app.knowledge import models as knowledge_models  # noqa: F401
from app.notifications import models as notification_models  # noqa: F401
from app.pets import models as pets_models  # noqa: F401
from app.photos import models as photos_models  # noqa: F401
from app.schedules import models as schedules_models  # noqa: F401

__all__ = ["Base"]
