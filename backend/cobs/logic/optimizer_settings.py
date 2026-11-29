from cobs.models.tournament import Tournament
from cobs.schemas.optimizer import OptimizerSettings


def settings_for(tournament: Tournament) -> OptimizerSettings:
    """The tournament's optimizer values; NULL means the shared defaults.

    A set stored by another code version may lack keys (they come from the
    defaults) or carry unknown ones (they are ignored). Out-of-range values
    raise ValidationError on purpose.
    """
    stored = tournament.optimizer_config
    if stored is None:
        return OptimizerSettings()
    return OptimizerSettings.model_validate(
        {k: v for k, v in stored.items() if k in OptimizerSettings.model_fields}
    )


def stored_value(settings: OptimizerSettings) -> dict | None:
    """What goes into tournaments.optimizer_config: NULL when equal to the defaults."""
    if settings.optimizer_values() == OptimizerSettings().optimizer_values():
        return None
    return settings.optimizer_values()
