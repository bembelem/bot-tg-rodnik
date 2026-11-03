from rodnik.core.models import Submitter
from rodnik.core.services.registrations import Guardian

# обязательная часть заявки: родитель подает с согласием
FORM = {
    "guardian": Guardian("Анна Иванова", "+7 900 123-45-67"),
    "submitted_by": Submitter.GUARDIAN,
    "consent": True,
}
