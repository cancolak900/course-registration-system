"""Static checks of the workflow definitions against the template."""
import json
import re

import pytest

from conftest import TEMPLATE
from flow import ROOT


def all_states(machine):
    for name, state in machine["States"].items():
        yield name, state
        for child in state.get("Branches", []) + [state.get("ItemProcessor")] * ("ItemProcessor" in state):
            yield from all_states(child)


@pytest.mark.parametrize("name", ["registration", "reporting"])
def test_definition(name):
    text = (ROOT / "statemachines" / f"{name}.asl.json").read_text()
    resource = TEMPLATE["Resources"][f"{name.capitalize()}Workflow"]["Properties"]
    assert set(re.findall(r"\$\{(\w+)\}", text)) == set(resource["DefinitionSubstitutions"])
    states = dict(all_states(json.loads(text)))
    for state_name, state in states.items():
        if state["Type"] == "Task":
            assert state["Retry"], f"{state_name} has no Retry"
    assert {"Task", "Parallel", "Fail", "Succeed"} <= {s["Type"] for s in states.values()}


def test_every_handler_is_deployed():
    files = {p.stem for p in (ROOT / "src" / "handlers").glob("[a-z]*.py")}
    deployed = {r["Properties"]["Handler"].split(".")[1] for r in TEMPLATE["Resources"].values()
                if r["Type"] == "AWS::Serverless::Function"}
    assert files == deployed
