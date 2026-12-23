"""TypeScript configs and workspace packages, resolved as the compiler does it.

The expected edges in ``CONFIGS`` and ``WORKSPACES`` were compared with TypeScript
5.9. It has no say in package versions, so npm settled that case. Each project is
its files, the edges the scan follows, and the gaps it must report.
"""

from __future__ import annotations

import json
import unittest
from typing import Any

from test_arch_real_layouts import ProjectCase, arch_imports

LEAF = "export {}\n"


def config(paths: dict[str, list[str]] | None = None, **more: Any) -> str:
    options = {} if paths is None else {"paths": paths}
    options.update(more.pop("options", {}))
    return json.dumps({"compilerOptions": options, **more})


def package(name: str, **more: Any) -> str:
    return json.dumps({"name": name, **more})


def load(*names: str) -> str:
    return "".join(f"import '{name}'\n" for name in names)


Project = tuple[dict[str, str], dict[str, tuple[str, ...]], tuple[str, ...]]

CONFIGS: dict[str, Project] = {
    "a chain without suffixes, read from the folder that defines the paths": (
        {
            "tsconfig.json": config(extends="./config/middle"),
            "config/middle.json": config(extends="./deep/base"),
            "config/deep/base.json": config({"@/*": ["../../app/*"]}),
            "app/a.ts": load("@/b", "react"),
            "app/b.ts": LEAF,
        },
        {"app/a.ts": ("app/b.ts",)},
        (),
    ),
    "a list, where later wins and paths are replaced whole": (
        {
            "tsconfig.json": config(extends=["./one.json", "./two.json"]),
            "one.json": config({"@/*": ["old/*"], "~/*": ["old/*"]}),
            "two.json": config({"@/*": ["new/*"]}),
            "old/b.ts": LEAF,
            "new/b.ts": LEAF,
            "app/a.ts": load("@/b", "~/b"),
        },
        {"app/a.ts": ("new/b.ts",)},
        ("app/a.ts -> ~/b",),
    ),
    "own paths replace the inherited ones": (
        {
            "tsconfig.json": config({"@/*": ["new/*"]}, extends="./base.json"),
            "base.json": config({"@/*": ["old/*"], "~/*": ["old/*"]}),
            "old/b.ts": LEAF,
            "new/b.ts": LEAF,
            "app/a.ts": load("@/b", "~/b"),
        },
        {"app/a.ts": ("new/b.ts",)},
        ("app/a.ts -> ~/b",),
    ),
    "paths start at an inherited baseUrl": (
        {
            "tsconfig.json": config({"@/*": ["./*"]}, extends="./config/base.json"),
            "config/base.json": config(options={"baseUrl": "../app"}),
            "app/a.ts": load("@/b", "parts/c"),
            "app/b.ts": LEAF,
            "app/parts/c.ts": LEAF,
        },
        {"app/a.ts": ("app/b.ts", "app/parts/c.ts")},
        (),
    ),
    "a config that extends itself in a circle": (
        {
            "tsconfig.json": config(extends="./other.json"),
            "other.json": config({"@/*": ["./app/*"]}, extends="./tsconfig.json"),
            "app/a.ts": load("@/b"),
            "app/b.ts": LEAF,
        },
        {"app/a.ts": ("app/b.ts",)},
        (),
    ),
    "a package config that points back at the project": (
        {
            "tsconfig.json": config(extends="@acme/config/strict"),
            "node_modules/@acme/config/strict.json": config(
                {"@/*": ["${configDir}/app/*"]}
            ),
            "app/a.ts": load("@/b"),
            "app/b.ts": LEAF,
        },
        {"app/a.ts": ("app/b.ts",)},
        (),
    ),
    "a package that names its config": (
        {
            "tsconfig.json": config(extends="acme-config"),
            "node_modules/acme-config/package.json": package(
                "acme-config", tsconfig="shared.json"
            ),
            "node_modules/acme-config/shared.json": config(
                {"@/*": ["${configDir}/app/*"]}
            ),
            "app/a.ts": load("@/b"),
            "app/b.ts": LEAF,
        },
        {"app/a.ts": ("app/b.ts",)},
        (),
    ),
    "the closest config decides, and jsconfig counts": (
        {
            "tsconfig.json": config({"@/*": ["./web/*"]}),
            "web/a.ts": load("@/b"),
            "web/b.ts": LEAF,
            "api/tsconfig.json": config({"@/*": ["./lib/*"]}),
            "api/jsconfig.json": config({"@/*": ["./wrong/*"]}),
            "api/a.ts": load("@/b"),
            "api/lib/b.ts": LEAF,
            "old/jsconfig.json": config({"@/*": ["./code/*"]}),
            "old/a.js": load("@/b"),
            "old/code/b.js": LEAF,
        },
        {
            "web/a.ts": ("web/b.ts",),
            "api/a.ts": ("api/lib/b.ts",),
            "old/a.js": ("old/code/b.js",),
        },
        (),
    ),
    "a Vite project keeps its paths in the referenced config": (
        {
            "tsconfig.json": config(
                files=[],
                references=[
                    {"path": "./tsconfig.node.json"},
                    {"path": "./tsconfig.app.json"},
                ],
            ),
            "tsconfig.app.json": config({"@/*": ["./src/*"]}, include=["src"]),
            "tsconfig.node.json": config({"@/*": ["./*"]}, include=["vite.config.ts"]),
            "vite.config.ts": load("@/plugin"),
            "plugin.ts": LEAF,
            "src/a.ts": load("@/b"),
            "src/b.ts": LEAF,
        },
        {"vite.config.ts": ("plugin.ts",), "src/a.ts": ("src/b.ts",)},
        (),
    ),
    "a config leaves files to the one above it": (
        {
            "tsconfig.json": config({"@/*": ["./shared/*"]}),
            "shared/b.ts": LEAF,
            "web/tsconfig.json": config(
                {"@/*": ["./src/*"]},
                files=["main.ts"],
                include=["src/**/*.ts"],
                exclude=["src/old"],
            ),
            "web/main.ts": load("@/b"),
            "web/other.ts": load("@/b"),
            "web/src/b.ts": LEAF,
            "web/src/old/a.ts": load("@/b"),
        },
        {
            "web/main.ts": ("web/src/b.ts",),
            "web/other.ts": ("shared/b.ts",),
            "web/src/old/a.ts": ("shared/b.ts",),
        },
        (),
    ),
    "referenced folders that refer to each other": (
        {
            "tsconfig.json": config(files=[], references=[{"path": "./web"}]),
            "web/tsconfig.json": config(
                files=[], references=[{"path": "../tsconfig.json"}, {"path": "./app"}]
            ),
            "web/app/tsconfig.json": config({"@/*": ["../lib/*"]}, include=[".."]),
            "web/lib/a.ts": load("@/b"),
            "web/lib/b.ts": LEAF,
        },
        {"web/lib/a.ts": ("web/lib/b.ts",)},
        (),
    ),
}

WORKSPACES: dict[str, Project] = {
    "npm, with a nested list, an exclusion and any depth": (
        {
            "package.json": package(
                "top", workspaces={"packages": ["./libs/**", "!libs/old/**"]}
            ),
            "libs/ui/package.json": package("@acme/ui", main="index.ts"),
            "libs/ui/index.ts": load("@acme/deep", "@acme/old", "lodash"),
            "libs/group/deep/package.json": package("@acme/deep", main="./index.js"),
            "libs/group/deep/index.ts": load("@acme/ui"),
            "libs/old/package.json": package("@acme/old", main="index.ts"),
            "libs/old/index.ts": LEAF,
        },
        {
            "libs/ui/index.ts": ("libs/group/deep/index.ts",),
            "libs/group/deep/index.ts": ("libs/ui/index.ts",),
        },
        (),
    ),
    "exports that name build output": (
        {
            "package.json": package("top", workspaces=["packages/*"]),
            "packages/kit/package.json": package(
                "kit",
                exports={
                    ".": {
                        "types": "./dist/index.d.ts",
                        "import": "./dist/esm/index.mjs",
                        "require": "./dist/cjs/index.cjs",
                    },
                    "./tools": "./dist/tools.js",
                    "./parts/*": {"default": "./dist/parts/*.js"},
                    "./parts/secret": None,
                    "./styles.css": "./dist/styles.css",
                },
            ),
            "packages/kit/src/index.ts": LEAF,
            "packages/kit/src/tools/index.ts": LEAF,
            "packages/kit/src/parts/one.tsx": LEAF,
            "packages/kit/src/parts/secret.ts": LEAF,
            "packages/app/package.json": package("app"),
            "packages/app/a.ts": load(
                "kit", "kit/tools", "kit/parts/one", "kit/styles.css"
            ),
            "packages/app/b.ts": load("kit/parts/secret", "kit/src/tools"),
        },
        {
            "packages/app/a.ts": (
                "packages/kit/src/index.ts",
                "packages/kit/src/parts/one.tsx",
                "packages/kit/src/tools/index.ts",
            )
        },
        (
            "packages/app/b.ts -> kit/parts/secret",
            "packages/app/b.ts -> kit/src/tools",
        ),
    ),
    "a package without exports": (
        {
            "package.json": package("top", workspaces=["packages/{kit,bare,app}"]),
            "packages/kit/package.json": package("kit", main="dist/main.cjs.js"),
            "packages/kit/src/index.ts": LEAF,
            "packages/kit/src/extra.ts": LEAF,
            "packages/bare/package.json": package("bare"),
            "packages/bare/index.js": LEAF,
            "packages/app/package.json": package("app"),
            "packages/app/a.ts": load("kit", "kit/src/extra", "kit/dist/extra", "bare"),
            "packages/app/b.ts": load("kit/extra"),
        },
        {
            "packages/app/a.ts": (
                "packages/bare/index.js",
                "packages/kit/src/extra.ts",
                "packages/kit/src/index.ts",
            )
        },
        ("packages/app/b.ts -> kit/extra",),
    ),
    "import and require can lead to different files": (
        {
            "package.json": package("top", workspaces=["packages/*"]),
            "packages/kit/package.json": package(
                "kit", exports={"require": "./old.cjs", "import": "./new.mjs"}
            ),
            "packages/kit/old.cjs": "",
            "packages/kit/new.mjs": LEAF,
            "packages/app/package.json": package("app"),
            "packages/app/a.mjs": load("kit"),
            "packages/app/b.cjs": "require('kit')\n",
        },
        {
            "packages/app/a.mjs": ("packages/kit/new.mjs",),
            "packages/app/b.cjs": ("packages/kit/old.cjs",),
        },
        (),
    ),
    "names that start with a hash, and a package that imports itself": (
        {
            "package.json": package(
                "solo",
                exports={"./api": "./src/api.ts"},
                imports={
                    "#db": {"node": "./src/db.ts", "default": "./src/web.ts"},
                    "#parts/*": "./src/parts/*.js",
                    "#sum": "lodash",
                    "#loop": "#loop",
                },
                dependencies={"lodash": "4"},
            ),
            "src/a.ts": load("#db", "#parts/one", "#sum", "#gone", "#loop", "solo/api"),
            "src/db.ts": LEAF,
            "src/web.ts": LEAF,
            "src/api.ts": LEAF,
            "src/parts/one.ts": LEAF,
        },
        {"src/a.ts": ("src/api.ts", "src/db.ts", "src/parts/one.ts")},
        ("src/a.ts -> #gone", "src/a.ts -> #loop"),
    ),
    "conditions that a config adds, and node's own that a bundler ignores": (
        {
            "package.json": package(
                "solo",
                imports={
                    "#db": {"node": "./node.ts", "default": "./web.ts"},
                    "#own": {"@acme/source": "./own.ts", "default": "./web.ts"},
                    "#other": {"browser": "./other.ts"},
                },
            ),
            "tsconfig.json": config(
                options={
                    "module": "esnext",
                    "moduleResolution": "Bundler",
                    "customConditions": ["@acme/source"],
                }
            ),
            "a.ts": load("#db", "#own", "#other"),
            "node.ts": LEAF,
            "web.ts": LEAF,
            "own.ts": LEAF,
            "other.ts": LEAF,
        },
        {"a.ts": ("own.ts", "web.ts")},
        ("a.ts -> #other",),
    ),
    "a shared config that lives in the workspace": (
        {
            "package.json": package("top", workspaces=["packages/*"]),
            "packages/config/package.json": package("@acme/config"),
            "packages/config/base.json": config(
                {"@/*": ["${configDir}/code/*"]}, options={"strict": True}
            ),
            "packages/app/package.json": package("app"),
            "packages/app/tsconfig.json": config(extends="@acme/config/base.json"),
            "packages/app/code/a.ts": load("@/b"),
            "packages/app/code/b.ts": LEAF,
        },
        {"packages/app/code/a.ts": ("packages/app/code/b.ts",)},
        (),
    ),
    "a declared version, link or other name decides which copy is meant": (
        {
            "package.json": package("top", workspaces=["packages/*"]),
            "packages/kit/package.json": package("kit", version="3.1.0"),
            "packages/kit/index.ts": LEAF,
            "extra/tool/package.json": package("tool"),
            "extra/tool/index.ts": LEAF,
            "packages/new/package.json": package(
                "new",
                dependencies={
                    "kit": "^3.0.0",
                    "tool": "file:../../extra/tool",
                    "archive": "file:../archive.tgz",
                },
            ),
            "packages/new/a.ts": load("kit", "tool", "archive"),
            "packages/old/package.json": package(
                "old", dependencies={"kit": "~2.4.0", "@x/kit": "npm:kit@3"}
            ),
            "packages/old/a.ts": load("kit", "@x/kit"),
        },
        {"packages/new/a.ts": ("extra/tool/index.ts", "packages/kit/index.ts")},
        (),
    ),
}


class ScriptProjectTests(ProjectCase):
    def edges_and_gaps(
        self, src: str = "."
    ) -> tuple[dict[str, tuple[str, ...]], tuple[str, ...]]:
        found = self.scan(src)
        edges = {f.rel_path: f.file_imports for f in found.files if f.file_imports}
        return edges, found.unresolved

    def check(self, projects: dict[str, Project]) -> None:
        for label, (files, edges, gaps) in projects.items():
            with self.subTest(label):
                self.setUp()
                self.write(files)
                self.assertEqual(self.edges_and_gaps(), (edges, gaps))

    def test_configs(self) -> None:
        self.check(CONFIGS)

    def test_workspaces(self) -> None:
        self.check(WORKSPACES)

    def test_a_cycle_between_two_packages_is_found(self) -> None:
        self.write(
            {
                "package.json": package("top", workspaces=["orders", "billing"]),
                "orders/package.json": package("@acme/orders", main="dist/index.js"),
                "orders/src/index.ts": load("@acme/billing"),
                "billing/package.json": package("@acme/billing", main="dist/index.js"),
                "billing/src/index.ts": load("@acme/orders"),
            }
        )
        code, out, _ = self.run_cli()
        self.assertEqual(code, 0)
        self.assertIn("OK · 2/2 source files", out)
        self.assertIn("Cycles: 1", out)
        self.assertNotIn("deep import", str(self.report()["cuts"]))

    def pnpm(self, listed: str, **more: str) -> None:
        self.write(
            {
                "pnpm-workspace.yaml": listed,
                "packages/kit/package.json": package("@acme/kit", version="1.0.0"),
                "packages/kit/index.ts": LEAF,
                "packages/app/package.json": package(
                    "app", dependencies={"@acme/kit": "workspace:*", "react": "19"}
                ),
                "packages/app/a.ts": load("@acme/kit", "react"),
                **more,
            }
        )

    def test_each_way_to_write_a_pnpm_list(self) -> None:
        lists = (
            "packages:\n  - 'packages/*'\n",
            'nodeLinker: hoisted\npackages:\n# all\n\n- "packages/*" # here\nother: 1\n',
            "packages: ['x/*', packages/*]\n",
        )
        for listed in lists:
            with self.subTest(listed):
                self.setUp()
                self.pnpm(listed)
                edges = {"packages/app/a.ts": ("packages/kit/index.ts",)}
                self.assertEqual(self.edges_and_gaps(), (edges, ()))

    def test_a_promised_package_that_is_not_there_is_a_gap(self) -> None:
        self.pnpm("packages:\n  - packages/app\n  - '!packages/none'\n")
        gaps = ("packages/app/a.ts -> @acme/kit",)
        self.assertEqual(self.edges_and_gaps(), ({}, gaps))

    def test_pnpm_links_only_what_a_package_asks_for(self) -> None:
        self.pnpm("packages:\n  - packages/*\n")
        self.write({"packages/app/package.json": package("app")})
        gaps = ("packages/app/a.ts -> @acme/kit",)
        self.assertEqual(self.edges_and_gaps(), ({}, gaps))

    def test_the_pnpm_lockfile_beats_every_guess(self) -> None:
        versions = {
            "link:../kit": ("packages/kit/index.ts",),
            "file:packages/kit(react@19.0.0)": ("packages/kit/index.ts",),
            "1.0.0": None,
        }
        for version, linked in versions.items():
            with self.subTest(version):
                self.setUp()
                self.pnpm("packages:\n  - packages/*\n")
                manifest = package("app", dependencies={"@acme/kit": "^1.0.0"})
                lock = (
                    "lockfileVersion: '9.0'\n\nimporters:\n\n  .:\n    tools: {}\n---\n"
                    "importers:\n\n  packages/app:\n    dependencies:\n"
                    "      '@acme/kit':\n        specifier: ^1.0.0\n"
                    f"        version: {version}\n\npackages:\n\n  x@1: {{}}\n"
                )
                self.write(
                    {"packages/app/package.json": manifest, "pnpm-lock.yaml": lock}
                )
                edges = {"packages/app/a.ts": linked} if linked else {}
                self.assertEqual(self.edges_and_gaps(), (edges, ()))

    def test_an_old_workspace_list_from_lerna(self) -> None:
        self.write(
            {
                "lerna.json": json.dumps({"packages": ["packages/*"]}),
                "packages/a/package.json": package("a"),
                "packages/a/index.js": "require('b')\n",
                "packages/b/package.json": package("b", module="lib/index.js"),
                "packages/b/index.js": LEAF,
            }
        )
        edges = {"packages/a/index.js": ("packages/b/index.js",)}
        self.assertEqual(self.edges_and_gaps(), (edges, ()))

    def test_a_name_that_two_packages_claim_is_a_gap(self) -> None:
        self.write(
            {
                "package.json": package("top", workspaces=["packages/*"]),
                "packages/a/package.json": package("twin"),
                "packages/a/index.ts": LEAF,
                "packages/b/package.json": package("twin"),
                "packages/b/index.ts": LEAF,
                "app.ts": load("twin"),
            }
        )
        self.assertEqual(self.edges_and_gaps(), ({}, ("app.ts -> twin",)))

    def test_an_installed_copy_and_a_project_apart_are_outside(self) -> None:
        self.write(
            {
                "package.json": package("top", workspaces=["packages/*"]),
                "packages/kit/package.json": package("kit"),
                "packages/kit/index.ts": LEAF,
                "packages/app/package.json": package("app", dependencies={"kit": "*"}),
                "packages/app/node_modules/kit/index.js": LEAF,
                "packages/app/a.ts": load("kit"),
                "examples/one/package.json": package("one", dependencies={"kit": "*"}),
                "examples/one/a.ts": load("kit"),
            }
        )
        self.assertEqual(self.edges_and_gaps(), ({}, ()))

    def test_a_link_in_node_modules_leads_to_the_source(self) -> None:
        self.write(
            {
                "package.json": package("top", workspaces=["packages/*"]),
                "packages/kit/package.json": package("kit", version="2.0.0"),
                "packages/kit/index.ts": LEAF,
                "app.ts": load("kit"),
            }
        )
        (self.root / "node_modules").mkdir()
        (self.root / "node_modules/kit").symlink_to(self.root / "packages/kit")
        edges = {"app.ts": ("packages/kit/index.ts",)}
        self.assertEqual(self.edges_and_gaps(), (edges, ()))

    def test_a_package_outside_the_scan_stays_silent(self) -> None:
        self.write(
            {
                "package.json": package("top", workspaces=["packages/*"]),
                "packages/kit/package.json": package("kit"),
                "packages/kit/index.ts": LEAF,
                "packages/app/package.json": package("app"),
                "packages/app/a.ts": load("kit"),
            }
        )
        self.assertEqual(self.edges_and_gaps("packages/app"), ({}, ()))

    def test_a_missing_package_config_counts_only_when_it_can_matter(self) -> None:
        shared = {"extends": "@tsconfig/node20/tsconfig.json"}
        gap = ("tsconfig.json -> @tsconfig/node20/tsconfig.json",)
        own = package("top", dependencies={"react": "19"})
        cases = {
            "every import is explained": (
                config(**shared),
                load("react", "react/x", "fs", "node:os"),
                (),
            ),
            "a name that nothing explains": (config(**shared), load("lib/b"), gap),
            "own paths replace it": (config({}, **shared), load("lib/b"), ()),
        }
        for label, (text, code, gaps) in cases.items():
            with self.subTest(label):
                self.setUp()
                self.write({"tsconfig.json": text, "package.json": own, "a.ts": code})
                self.assertEqual(self.edges_and_gaps(), ({}, gaps))

    def test_a_package_that_types_describe_is_outside(self) -> None:
        self.write(
            {
                "tsconfig.json": config({"*": ["types/*"]}),
                "node_modules/@types/acme__kit/index.d.ts": "",
                "a.ts": load("@acme/kit", "gone", "virtual:pages"),
            }
        )
        self.assertEqual(self.edges_and_gaps(), ({}, ("a.ts -> gone",)))

    def test_a_config_that_cannot_be_read_is_a_gap(self) -> None:
        cases = {
            "tsconfig.json -> ./gone": {"tsconfig.json": config(extends="./gone")},
            "web/tsconfig.json": {"web/tsconfig.json": "{oops"},
            "web/jsconfig.json": {"web/jsconfig.json": "[]"},
            "tsconfig.json": {"tsconfig.json": config(files=[], references=[1])},
            "web/package.json": {"web/package.json": "{oops"},
        }
        for gap, files in cases.items():
            with self.subTest(gap):
                self.setUp()
                self.write({"web/a.ts": load("react"), **files})
                self.assertEqual(self.edges_and_gaps(), ({}, (gap,)))

    def test_a_dead_end_below_the_base_folder_is_a_gap(self) -> None:
        self.write(
            {
                "tsconfig.json": config(options={"baseUrl": "."}),
                "app/a.ts": load("app/b", "app/gone", "react"),
                "app/b.ts": LEAF,
            }
        )
        edges = {"app/a.ts": ("app/b.ts",)}
        self.assertEqual(self.edges_and_gaps(), (edges, ("app/a.ts -> app/gone",)))

    def test_relative_names_lead_to_the_source(self) -> None:
        self.write(
            {
                "package.json": package("solo"),
                "bin/run.js": load("../dist/cli.js", "../node_modules/x/y.js"),
                "src/cli.ts": load(".", "./part", "./shape", "./both.js"),
                "src/index.ts": LEAF,
                "src/both.ts": LEAF,
                "src/both.js": LEAF,
                "src/shape.d.ts": LEAF,
                "src/part/package.json": json.dumps({"main": "./main.js"}),
                "src/part/main.ts": load(".."),
            }
        )
        edges = {
            "bin/run.js": ("src/cli.ts",),
            "src/cli.ts": (
                "src/both.ts",
                "src/index.ts",
                "src/part/main.ts",
                "src/shape.d.ts",
            ),
            "src/part/main.ts": ("src/index.ts",),
        }
        self.assertEqual(self.edges_and_gaps(), (edges, ()))

    def test_a_name_that_no_disk_accepts_does_not_stop_the_scan(self) -> None:
        long = "x" * 5000
        self.write(
            {
                "tsconfig.json": config({"~*": ["./*"]}),
                "a.ts": load(f"data:text/javascript,{long}", long, f"./{long}"),
            }
        )
        self.assertEqual(self.edges_and_gaps(), ({}, (f"a.ts -> ./{long}",)))

    def test_a_resolver_without_a_project_reads_relative_names(self) -> None:
        resolver = arch_imports.ScriptResolver({"a.ts", "b.ts"})
        self.assertEqual(resolver.imports(load("./b", "react"), "a.ts"), ([], {"b.ts"}))
        self.assertEqual(resolver.unresolved, [])


if __name__ == "__main__":
    unittest.main()
