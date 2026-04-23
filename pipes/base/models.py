from django.contrib.auth.models import User
from django.db import models, IntegrityError

from pipes.base.utils import generate_object_public_id


class BaseModel(models.Model):
    PUBLIC_ID_PREFIX = None

    # Custom unique public identifier
    public_id = models.CharField(verbose_name='Public ID', max_length=12, unique=True, editable=False)

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if self.PUBLIC_ID_PREFIX is None:
            raise ValueError(f"{self.__class__.__name__} must define an PUBLIC_ID_PREFIX class attribute")

        if not self.public_id:
            # Generate unique public identifier with retries
            max_attempts = 10
            for attempt in range(max_attempts):
                self.public_id = generate_object_public_id(self.PUBLIC_ID_PREFIX)
                try:
                    super().save(*args, **kwargs)
                    return
                except IntegrityError:
                    if attempt == max_attempts - 1:
                        raise ValueError(
                            f"Could not generate unique public id for {self.__class__.__name__} "
                            f"after {max_attempts} attempts"
                        )
                    continue
        else:
            super().save(*args, **kwargs)
