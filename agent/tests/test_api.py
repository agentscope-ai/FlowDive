"""Check the public desktop API without starting the application or a model."""

from inspect import isabstract

from reme_app import Application

from flowdive import FlowDive
from flowdive.components import BaseBackground, BaseForeground, BaseInference, BaseSession
from flowdive.components.background import CodexBackground
from flowdive.components.foreground import Desktop
from flowdive.components.inference import Responses
from flowdive.components.session import LocalSession
from flowdive.components.speech import BaseSpeech, LocalSpeech
from flowdive.schema import Manage, ReadMaterial
from flowdive.steps import History, ManageStep, ReadMaterialStep


def test_public_contracts_match_registered_backends(tmp_path):
    assert issubclass(FlowDive, Application)
    plan = FlowDive.plan({"workspace": {"root": str(tmp_path)}})
    config = plan.config
    for base, implementation in (
        (BaseBackground, CodexBackground),
        (BaseForeground, Desktop),
        (BaseInference, Responses),
        (BaseSession, LocalSession),
        (BaseSpeech, LocalSpeech),
    ):
        assert isabstract(base)
        assert issubclass(implementation, base)
        backend = config.components[base.component_type]["default"].backend
        assert plan.registry.get(base.component_type, backend) is implementation

    for job, step in (("history", History), ("manage", ManageStep), ("read_material", ReadMaterialStep)):
        backend = config.jobs[job].steps[0]["backend"]
        assert plan.registry.get("step", backend) is step
    assert ManageStep.input_model is Manage
    assert ReadMaterialStep.input_model is ReadMaterial
