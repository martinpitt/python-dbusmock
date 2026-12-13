# Configuration file for the Sphinx documentation builder.
#
# For the full list of built-in configuration values, see the documentation:
# https://www.sphinx-doc.org/en/master/usage/configuration.html

# -- Project information -----------------------------------------------------
# https://www.sphinx-doc.org/en/master/usage/configuration.html#project-information

project = "python-dbusmock"
copyright = "2023 - 2025, Martin Pitt"  # ruff: ignore[builtin-variable-shadowing]
author = "Martin Pitt"

try:
    # created by setuptools_scm
    from dbusmock._version import __version__ as release
except ImportError:
    release = "0.git"

# -- General configuration ---------------------------------------------------
# https://www.sphinx-doc.org/en/master/usage/configuration.html#general-configuration

extensions = [
    "sphinx.ext.autodoc",
    "sphinx.ext.viewcode",
    "sphinx.ext.intersphinx",
    "sphinx.ext.napoleon",
    "myst_parser",
    "autoapi.extension",
]

# `name` in docstrings links to that Python object; use ``name`` for other literals
default_role = "py:obj"

# External types in signatures and base classes; intersphinx could resolve them, but would need network access
nitpick_ignore = [
    ("py:class", "dbus.Bus"),
    ("py:class", "dbus.bus.Connection"),
    ("py:class", "dbus.connection.Connection"),
    ("py:class", "dbus.proxies.ProxyObject"),
    ("py:class", "pathlib.Path"),
    ("py:class", "subprocess.Popen"),
    ("py:obj", "dbus.service.Object"),
    ("py:obj", "enum.Enum"),
    ("py:obj", "unittest.TestCase"),
]

exclude_patterns = []

# -- Options for HTML output -------------------------------------------------
# https://www.sphinx-doc.org/en/master/usage/configuration.html#options-for-html-output

html_theme = "sphinx_rtd_theme"


autoapi_dirs = ["../dbusmock"]
autoapi_type = "python"
autoapi_member_order = "bysource"
# index.rst links to the dbusmock package directly; avoid an extra index page
autoapi_add_toctree_entry = False
autoapi_options = [
    "members",
    "undoc-members",
    "show-inheritance",
    "show-module-summary",
    "special-members",
    "imported-members",
]
