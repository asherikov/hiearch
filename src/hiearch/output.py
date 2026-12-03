"""Module for handling generic output tasks such as resource resolution and copying."""

import os

from . import util


def resolve_resource_path(resource_path, resource_dirs, temp_dir, copied_resources):
    if resource_path in copied_resources:
        return resource_path

    relative_path = None

    if os.path.exists(resource_path):
        relative_path = util.copy_resource(resource_path, temp_dir)

    if resource_dirs:
        for resource_dir in resource_dirs:
            full_path = os.path.join(resource_dir, resource_path)
            if os.path.exists(full_path):
                relative_path = util.copy_resource(full_path, temp_dir)

    if relative_path is not None:
        copied_resources.add(relative_path)
        return relative_path

    raise RuntimeError(f'Resource not found: {resource_path}')


def resolve_view_resources(view, temp_dir, resource_dirs, copied_resources):
    substitutions = view.get('substitutions') or {}
    resolved = {}
    for mode in ('node', 'scope'):
        mode_substitutions = dict(substitutions.get(mode, {}))
        for subst_key, subst_value in mode_substitutions.items():
            if subst_key.startswith("resource_"):
                mode_substitutions[subst_key] = resolve_resource_path(
                    subst_value, resource_dirs, temp_dir, copied_resources)
        resolved[mode] = mode_substitutions
    view['substitutions'] = resolved

    graphviz = dict(view.get('graphviz') or {})
    for mode in ('node', 'scope'):
        mode_graphviz = dict(graphviz.get(mode, {}))
        if 'image' in mode_graphviz:
            mode_graphviz['image'] = resolve_resource_path(
                mode_graphviz['image'], resource_dirs, temp_dir, copied_resources)
        graphviz[mode] = mode_graphviz
    view['graphviz'] = graphviz
    return copied_resources


def resolve_resources(node_ids, nodes, temp_dir, resource_dirs, copied_resources):
    for node_id in node_ids:
        node = nodes[node_id]
        for mode in ('node', 'scope'):
            substitutions = node['substitutions'][mode]
            for subst_key, subst_value in substitutions.items():
                if subst_key.startswith("resource_"):
                    relative_path = resolve_resource_path(subst_value, resource_dirs, temp_dir, copied_resources)
                    node['substitutions'][mode][subst_key] = relative_path

            graphviz = node['graphviz'][mode]
            if 'image' in graphviz:
                relative_path = resolve_resource_path(graphviz['image'], resource_dirs, temp_dir, copied_resources)
                graphviz['image'] = relative_path

    return copied_resources
