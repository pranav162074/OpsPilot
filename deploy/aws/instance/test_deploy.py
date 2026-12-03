"""Tests deploy.sh without AWS or a cluster: fake `aws`, `kubectl` and instance metadata on
PATH, the real kustomize (through kubectl) to render the manifests, and a fake smoke test.
Checks what it would create: the Secret, the release's images and settings, the pull secret.

    python deploy/aws/instance/test_deploy.py      (needs bash, jq, kubectl; stdlib only)
"""

from __future__ import annotations

import base64
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEPLOY_DIR = HERE.parents[1]  # the repository's deploy/
KUBECTL = shutil.which("kubectl") or os.environ.get("KUBECTL", "")

CONFIG = {
    "region": "ap-south-1",
    "db_host": "opspilot.abc.ap-south-1.rds.amazonaws.com",
    "db_port": 5432,
    "db_name": "opspilot",
    "db_secret_arn": "arn:aws:secretsmanager:ap-south-1:111122223333:secret:rds!db-1",
    "app_secret_arn": "arn:aws:secretsmanager:ap-south-1:111122223333:secret:opspilot/app",
    "documents_bucket": "opspilot-documents-111122223333-ap-south-1",
    "registry": "111122223333.dkr.ecr.ap-south-1.amazonaws.com",
    "api_repository": "111122223333.dkr.ecr.ap-south-1.amazonaws.com/opspilot-api",
    "web_repository": "111122223333.dkr.ecr.ap-south-1.amazonaws.com/opspilot-web",
}
# A password RDS might generate: everything in it must be escaped in the URL
DB_SECRET = {"username": "opspilot", "password": "p@ss/w:rd%#?"}

FAKE_AWS = r'''#!/usr/bin/env python3
import json, os, sys
state = os.environ["FAKE_STATE"]
args = sys.argv[1:]
def opt(name):
    return args[args.index(name) + 1]
with open(os.path.join(state, "aws.log"), "a") as log:
    log.write(" ".join(args[:2]) + "\n")
if args[:2] == ["ssm", "get-parameter"]:
    print(open(os.path.join(state, "config.json")).read())
elif args[:2] == ["ecr", "get-login-password"]:
    print("ecr-token-123")
elif args[:2] == ["secretsmanager", "get-secret-value"]:
    name = "db.json" if "rds" in opt("--secret-id") else "app.json"
    path = os.path.join(state, name)
    if not os.path.exists(path):
        sys.stderr.write("ResourceNotFoundException: no current version\n")
        sys.exit(254)
    print(open(path).read())
elif args[:2] == ["secretsmanager", "put-secret-value"]:
    src = opt("--secret-string").removeprefix("file://")
    with open(os.path.join(state, "app.json"), "w") as f:
        f.write(open(src).read())
    print("{}")
else:
    sys.exit(f"fake aws: unexpected {args}")
'''

# Records what it's asked to create; renders with the real kustomize
FAKE_KUBECTL = r'''#!/usr/bin/env python3
import os, shutil, subprocess, sys, time
state = os.environ["FAKE_STATE"]
args = sys.argv[1:]
with open(os.path.join(state, "kubectl.log"), "a") as log:
    log.write(" ".join(args) + "\n")
if args[:1] == ["kustomize"]:
    os.execv(os.environ["REAL_KUBECTL"], [os.environ["REAL_KUBECTL"], *args])
if "create" in args and "secret" in args:
    for a in args:
        for prefix in ("--from-env-file=", "--from-file=.dockerconfigjson="):
            if a.startswith(prefix):
                name = args[args.index("secret") + 2]
                shutil.copy(a[len(prefix):], os.path.join(state, f"secret-{name}"))
    print("kind: Secret")
elif args[:2] == ["apply", "-f"] and args[2] != "-":
    shutil.copy(args[2], os.path.join(state, "applied.yaml"))
elif args[:2] == ["apply", "-f"]:
    sys.stdin.read()
elif "port-forward" in args:
    time.sleep(30)
'''

FAKE_CURL = r'''#!/bin/bash
case "$*" in
  *"-X PUT"*) echo token ;;
  *placement/region*) echo ap-south-1 ;;
  *local-ipv4*) echo 10.40.0.10 ;;
  *) exit 22 ;;
esac
'''

FAKE_SMOKE = r'''import json, os, sys
open(os.path.join(os.environ["FAKE_STATE"], "smoke.json"), "w").write(json.dumps(sys.argv[1:]))
'''


def executable(path: Path, body: str) -> None:
    path.write_text(body)
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


@unittest.skipUnless(KUBECTL and shutil.which("jq"), "needs kubectl and jq")
class DeployTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.state = self.tmp / "state"
        self.state.mkdir()
        (self.state / "config.json").write_text(json.dumps(CONFIG))
        (self.state / "db.json").write_text(json.dumps(DB_SECRET))
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        executable(bin_dir / "aws", FAKE_AWS)
        executable(bin_dir / "kubectl", FAKE_KUBECTL)
        executable(bin_dir / "curl", FAKE_CURL)
        (bin_dir / "python3.11").symlink_to(sys.executable)
        # A release bundle: the repository's deploy/, with a smoke test that only records
        self.bundle = self.tmp / "release"
        shutil.copytree(DEPLOY_DIR, self.bundle / "deploy")
        (self.bundle / "deploy" / "smoke.py").write_text(FAKE_SMOKE)
        (self.tmp / "home").mkdir()
        (self.tmp / "run").mkdir()
        self.env = {
            **os.environ,
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "FAKE_STATE": str(self.state),
            "REAL_KUBECTL": KUBECTL,
            "OPSPILOT_HOME": str(self.tmp / "home"),
            "OPSPILOT_RUN_DIR": str(self.tmp / "run"),
        }

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp)

    def deploy(self, *args: str) -> subprocess.CompletedProcess[str]:
        script = self.bundle / "deploy" / "aws" / "instance" / "deploy.sh"
        return subprocess.run(
            ["bash", str(script), *args], env=self.env, capture_output=True, text=True, timeout=120
        )

    def secret_env(self) -> dict[str, str]:
        lines = (self.state / "secret-opspilot-secrets").read_text().splitlines()
        return dict(line.split("=", 1) for line in lines)

    def manifests(self) -> str:
        return (self.state / "applied.yaml").read_text()

    def test_first_deploy_generates_secrets_and_deploys_the_release(self) -> None:
        result = self.deploy("abc1234")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("generated: ADMIN_TOKEN, METRICS_TOKEN, INTEGRATIONS_KEY, GEMINI_API_KEY", result.stdout)

        stored = json.loads((self.state / "app.json").read_text())
        self.assertGreaterEqual(len(stored["ADMIN_TOKEN"]), 40)
        self.assertEqual(len(base64.urlsafe_b64decode(stored["INTEGRATIONS_KEY"])), 32)

        env = self.secret_env()
        self.assertEqual(
            env["DATABASE_URL"],
            "postgresql+asyncpg://opspilot:p%40ss%2Fw%3Ard%25%23%3F@"
            "opspilot.abc.ap-south-1.rds.amazonaws.com:5432/opspilot?ssl=require",
        )
        self.assertEqual(env["CELERY_BROKER_URL"], "redis://redis:6379/1")
        self.assertEqual(env["ADMIN_TOKEN"], stored["ADMIN_TOKEN"])

        out = self.manifests()
        self.assertIn(f"image: {CONFIG['api_repository']}:abc1234", out)
        self.assertIn(f"image: {CONFIG['web_repository']}:abc1234", out)
        self.assertNotIn("ghcr.io", out)
        # No model key: nothing paid is called
        self.assertIn("EMBEDDING_PROVIDER: hashing", out)
        self.assertIn("LLM_PROVIDER: none", out)
        self.assertIn("STORAGE_BACKEND: s3", out)
        self.assertIn(f"S3_BUCKET: {CONFIG['documents_bucket']}", out)
        self.assertIn("opspilot.io/release: abc1234", out)
        self.assertIn("kind: Ingress", out)
        self.assertNotIn("kind: PodDisruptionBudget", out)

        pull = json.loads((self.state / "secret-ecr-pull").read_text())
        auth = pull["auths"][CONFIG["registry"]]["auth"]
        self.assertEqual(base64.b64decode(auth).decode(), "AWS:ecr-token-123")

        smoke = json.loads((self.state / "smoke.json").read_text())
        self.assertEqual(smoke[smoke.index("--admin-token") + 1], stored["ADMIN_TOKEN"])
        self.assertEqual(smoke[smoke.index("--web") + 1], "http://10.40.0.10")
        self.assertEqual(os.readlink(self.tmp / "home" / "current"), str(self.bundle))

        kubectl = (self.state / "kubectl.log").read_text()
        self.assertIn("delete job opspilot-migrate", kubectl)
        self.assertIn("wait --for=condition=complete job/opspilot-migrate", kubectl)
        # Nothing with a secret in it is left behind
        self.assertEqual(list((self.tmp / "run").iterdir()), [])

    def test_later_deploys_keep_the_secrets_and_use_a_model_key_when_given(self) -> None:
        self.assertEqual(self.deploy("first").returncode, 0)
        stored = json.loads((self.state / "app.json").read_text())
        hash_before = [l for l in self.manifests().splitlines() if "opspilot.io/secrets" in l][0]
        stored["GEMINI_API_KEY"] = "AIza-test-key-not-real"
        (self.state / "app.json").write_text(json.dumps(stored))
        puts_before = (self.state / "aws.log").read_text().count("put-secret-value")

        result = self.deploy("second")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("generated: nothing", result.stdout)
        self.assertEqual((self.state / "aws.log").read_text().count("put-secret-value"), puts_before)
        self.assertEqual(self.secret_env()["ADMIN_TOKEN"], stored["ADMIN_TOKEN"])
        out = self.manifests()
        self.assertIn("EMBEDDING_PROVIDER: gemini", out)
        self.assertIn("LLM_PROVIDER: gemini", out)
        # The Secret changed, so the pods' annotation does too, and they restart with it
        hash_after = [l for l in out.splitlines() if "opspilot.io/secrets" in l][0]
        self.assertNotEqual(hash_before, hash_after)

    def test_refuses_a_tag_that_isnt_one(self) -> None:
        result = self.deploy("abc; rm -rf /")
        self.assertEqual(result.returncode, 2)
        self.assertFalse((self.state / "applied.yaml").exists())

    def test_the_timer_only_refreshes_the_pull_secret(self) -> None:
        result = self.deploy("--ecr-login-only")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.state / "secret-ecr-pull").exists())
        self.assertFalse((self.state / "secret-opspilot-secrets").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
