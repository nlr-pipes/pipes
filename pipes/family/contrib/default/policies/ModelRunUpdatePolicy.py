from pipes.family.common.policies import BaseUpdatePolicy


class ModelRunUpdatePolicy(BaseUpdatePolicy):
    # A model run has no scheduled dates and no name that another entity refers to (tasks and
    # project runs refer to models and datasets by name, never to a model run), so it has no
    # stage rules. Its field rules (`version`, `config` and `env_deps` conflict at every stage) are in
    # `field_rules/model_run.py`.
    pass
