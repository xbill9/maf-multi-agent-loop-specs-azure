"""Offline: what each agent's Container App may be reached by and is told."""

import unittest
from unittest import mock

from loopgen import azure
from loopgen.__main__ import apps, load_specs, names

LOOP = load_specs()
IDENTITY = {"id": "/id", "clientId": "client"}


class ContainerAppsTest(unittest.TestCase):
    def setUp(self):
        fake = mock.patch.object(azure, "az", return_value={"id": "12345678-aaaa-bbbb-cccc-000000000000"})
        fake.start()
        self.addCleanup(fake.stop)
        self.apps = apps(LOOP)

    def body(self, agent):
        return self.apps.body(agent, "image@sha256:0", "example.io", IDENTITY, list(LOOP["leaves"]), "192.0.2.1")["properties"]

    def test_only_the_orchestrator_is_external_and_only_for_the_caller(self):
        for name in names(LOOP):
            ingress = self.body(name)["configuration"]["ingress"]
            self.assertEqual(ingress["external"], name == "orchestrator", name)
        rules = self.body("orchestrator")["configuration"]["ingress"]["ipSecurityRestrictions"]
        self.assertEqual([(r["action"], r["ipAddressRange"]) for r in rules], [("Allow", "192.0.2.1/32")])

    def test_the_orchestrator_is_given_every_leafs_own_address(self):
        cards = {e["name"]: e["value"] for e in self.body("orchestrator")["template"]["containers"][0]["env"]}
        for name in LOOP["leaves"]:
            env = {e["name"]: e["value"] for e in self.body(name)["template"]["containers"][0]["env"]}
            self.assertEqual(cards[f"{name.upper()}_AGENT_CARD_URL"], env["APP_URL"] + "/a2a/app/.well-known/agent-card.json")
            self.assertIn(".internal.", env["APP_URL"])


if __name__ == "__main__":
    unittest.main()
