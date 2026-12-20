"""Send heavy public reads to the read replica and keep everything else on the primary."""

REPLICA_READ_MODELS = {
    ("funds", "fund"),
    ("funds", "fundnav"),
}


class PrimaryReplicaRouter:
    """Reads of public reference data use the replica; money records always use the primary.

    A replica can lag a little behind the primary, so anything a client has just changed,
    such as a subscription or a holding, must be read from the primary.
    """

    def db_for_read(self, model, **hints):
        instance = hints.get("instance")
        if instance is not None and instance._state.db:
            return instance._state.db
        if (model._meta.app_label, model._meta.model_name) in REPLICA_READ_MODELS:
            return "replica"
        return "default"

    def db_for_write(self, model, **hints):
        return "default"

    def allow_relation(self, obj1, obj2, **hints):
        return True

    def allow_migrate(self, db, app_label, model_name=None, **hints):
        return db == "default"
