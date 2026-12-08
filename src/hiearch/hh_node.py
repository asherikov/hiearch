"""Module for handling hiearch nodes and their processing."""

import copy
from collections import defaultdict

from . import util


default: dict = {
    'id': ['', ''],
    'scope': None,
    'style': {'node': None, 'scope': None},
    'graphviz': {'node': {}, 'scope': {}},
    'tags': {'default'},
    'substitutions': {'node': {}, 'scope': {}},
    # overriden
    'label': '',
    'in': [],
    'out': [],
    'child': [],
}


def gather(prop, node, must_exist_nodes):
    """Gather nodes that must exist based on property references."""
    if prop in node.keys() and node[prop] is not None:
        if isinstance(node[prop], list):
            must_exist_nodes = must_exist_nodes.union(set(node[prop]))
        else:
            must_exist_nodes.add(node[prop])
        return True
    return False


def add_style_tags(node, entities):
    """Add automatically generated style tags of both visualizations."""
    if not node.get('style_tags', True):
        return
    for key in ['node', 'scope']:
        style = util.referenced_style(node, key)
        if style is None:
            continue
        for ancestor in util.collect_style_ancestors(style, entities, key):
            node['tags'].add(f'hh:style:{ancestor}')


def merge_styles(secondary, primary, with_tags=True):
    if 'graphviz' in secondary:
        primary_style = primary.get('style', secondary.get('style', {}))
        primary_substitutions = primary.setdefault('substitutions', {})
        for mode in ('node', 'scope'):
            if mode == 'scope' and primary_style.get('scope') is not None:
                continue
            if mode in secondary['substitutions']:
                util.merge_dict_by_key(secondary['substitutions'], primary_substitutions, mode)

        primary_graphviz = primary.setdefault('graphviz', {})
        for group in ('node', 'scope'):
            if group == 'scope' and primary_style.get('scope') is not None:
                continue
            if group in secondary['graphviz']:
                util.merge_dict_by_key(secondary['graphviz'], primary_graphviz, group)

    return util.merge_style_result(secondary, primary, with_tags)


def postprocess(nodes, edges):
    """Post-process nodes after parsing."""
    util.check_key_existence(nodes.must_exist, nodes.entities, 'node')
    util.apply_styles(nodes.styled, nodes.entities, style_merger=merge_styles)

    for node in nodes.entities.values():
        node['out'] = set()
        node['in'] = set()
        node['child'] = set()

        original_scope = node['scope']
        if original_scope is not None:
            if isinstance(original_scope, list):
                node['scope'] = set(original_scope)

                if len(original_scope) != len(node['scope']):
                    raise RuntimeError(f'Duplicate scopes: {node["label"]} | scopes: [{original_scope}] | [{node["scope"]}]')
            else:
                node['scope'] = set([original_scope])

    for key, edge in edges.items():
        for dir_key in ['in', 'out']:
            nodes.entities[edge[dir_key]][dir_key].add(key)

    for key, node in nodes.entities.items():
        if node['scope'] is not None:
            for parent in node['scope']:
                nodes.entities[parent]['child'].add(key)

    for node in nodes.entities.values():
        if not isinstance(node['tags'], set):
            node['tags'] = util.ensure_set(node['tags'])
        if node['scope'] is not None:
            to_visit = set(node['scope'])
            visited = set()
            while to_visit:
                scope_id = to_visit.pop()
                if scope_id in visited:
                    continue
                visited.add(scope_id)
                node['tags'].add(f'hh:scope:{scope_id}')
                if scope_id in nodes.entities:
                    parent = nodes.entities[scope_id]
                    if parent.get('scope') is not None:
                        to_visit.update(parent['scope'] - visited)
        add_style_tags(node, nodes.entities)


def add_branch_to_tree(branch, tree, node_key_paths, scopes, index=0):
    """Add a branch to the tree structure recursively."""
    if index != len(branch):
        node_key = branch[index]
        if index + 1 < len(branch):
            if node_key in scopes:
                scopes[node_key].add(branch[index + 1])
            else:
                scopes[node_key] = set([branch[index + 1]])

        if len(tree) > 0 and node_key in tree.keys():
            tree[node_key] = {
                    'subtree': add_branch_to_tree(branch, tree[node_key]['subtree'], node_key_paths, scopes, index + 1),
                    'key_path': tree[node_key]['key_path']
            }
        else:
            tree[node_key] = {
                    'subtree': add_branch_to_tree(branch, {}, node_key_paths, scopes, index + 1),
                    'key_path': '.'.join(branch[:index + 1])
            }

        node_key_paths[node_key].add(tree[node_key]['key_path'])

    return tree


def build_tree(nodes, nodes_view):
    """Build the tree structure from nodes and view information."""
    rank = defaultdict(lambda: 0)

    branches = defaultdict(lambda: [])
    branch = [None]
    scope_stack = [sorted(nodes_view)]

    nonleaf = set()

    def sorted_scope(scope_set):
        result = sorted(scope_set)
        result.sort(key=lambda s: s in nodes_view)
        return result

    while len(scope_stack) > 0:
        if len(branch) > 0:
            branch.pop()
        updated_branch = False
        while scope_stack[-1] is not None and len(scope_stack[-1]) > 0:
            scope = scope_stack[-1].pop()

            if scope in branch:
                raise RuntimeError(f'Detected cycle in branch: {branch} | {scope}')
            if scope in nodes_view:
                rank[scope] += 1
                updated_branch = True
                branch.append(scope)
                if len(branch) > 1:
                    nonleaf.add(scope)

            child_scope = nodes[scope].get('scope')
            if child_scope is not None:
                scope_stack.append(sorted_scope(child_scope))
            else:
                scope_stack.append(None)

        if updated_branch:
            branches[branch[0]].append(copy.deepcopy(branch))

        scope_stack.pop()

    scopes = {}
    node_tree = {}
    node_key_paths = defaultdict(set)
    for key, branch_list in branches.items():
        # a node may appear both as a leaf and nonleaf in a view with
        # multiscoping, in such cases we should omit the leaf due to
        # redundancy
        if key in nonleaf:
            continue

        branch_list.sort(key=len, reverse=True)
        branch = branch_list[0]
        for branch_merge in branch_list[1:]:
            index = 0
            for node in branch_merge:
                # if we reached the end of the original branch, or the nodes do not match
                # find a place where the node must be inserted
                if index == len(branch) or node != branch[index]:
                    while index < len(branch) and rank[node] > rank[branch[index]]:
                        index += 1
                    if index < len(branch) and rank[node] == rank[branch[index]] and node > branch[index]:
                        index += 1
                    branch.insert(index, node)
                index += 1

        branch.reverse()
        node_tree = add_branch_to_tree(branch, node_tree, node_key_paths, scopes)


    return node_tree, node_key_paths, scopes


def normalize_style(node):
    """Normalize style specification of a node in place.

    The style specification is mapped onto the internal representation:
    'style' references the styles of the node and scope visualizations through
    its 'node' and 'scope' keys and 'style_tags' declares whether the tags of
    the referenced styles are inherited.

    'style' accepts either a style id or a subsection with 'node', 'scope' and
    'tags' keys, the 'style_notag' shorthand accepts a style id without a
    subsection and never inherits the tags of the referenced style. A plain
    style reference and 'style_notag' style both visualizations, an omitted
    'scope' key falls back to the style referenced by 'node', the node style
    applies to the scope visualization as well, an omitted 'node' key leaves
    the node visualization with its own attributes only. 'propagate_tags'
    controls whether tags of this node are inherited by nodes referencing it
    as a style. Deprecated mode specific label formats become the
    hh_label_format of the corresponding node or scope graphviz attributes.
    """
    if 'propagate_tags' in node and not isinstance(node['propagate_tags'], bool):
        raise RuntimeError(f'Node {node["id"]} propagate_tags must be a boolean')

    substitutions = node.get('substitutions')
    if substitutions is None:
        node['substitutions'] = {'node': {}, 'scope': {}}
    else:
        node['substitutions'] = {
            'node': dict(substitutions),
            'scope': dict(substitutions),
        }

    graphviz = node.get('graphviz')
    if graphviz is None:
        node['graphviz'] = {'node': {}, 'scope': {}}
    else:
        node_attrs = dict(graphviz)
        scope_attrs = dict(graphviz)
        has_label_format = 'hh_label_format' in graphviz
        has_node_label_format = 'node_label_format' in graphviz
        has_scope_label_format = 'scope_label_format' in graphviz
        mode_keys = [key for key in util.label_format_keys if key != 'hh_label_format' and key in graphviz]
        if mode_keys and has_label_format:
            raise RuntimeError(f'Node {node["id"]} cannot combine {mode_keys[0]} with hh_label_format')
        if has_node_label_format:
            node_attrs['hh_label_format'] = node_attrs.pop('node_label_format')
        node_attrs.pop('scope_label_format', None)
        scope_attrs.pop('node_label_format', None)
        if has_scope_label_format:
            scope_attrs['hh_label_format'] = scope_attrs.pop('scope_label_format')
        if has_label_format:
            scope_attrs['hh_label_format'] = node_attrs['hh_label_format']
        elif has_node_label_format and not has_scope_label_format:
            scope_attrs.pop('hh_label_format', None)
        node['graphviz'] = {'node': node_attrs, 'scope': scope_attrs}

    subsection = util.style_subsection(node, 'Node', ['node', 'scope', 'tags'], 'node')

    node.pop('style_notag', None)
    if subsection is None:
        # a plain style reference styles both visualizations of the node
        style = node.pop('style', None)
        if style is None:
            node['style'] = {'node': None, 'scope': None}
            return
        node['style'] = {'node': style, 'scope': style}
        node['style_tags'] = True
        return

    spec, with_tags = subsection

    node.pop('style', None)
    node_style = spec.get('node')
    scope = spec.get('scope')
    node['style'] = {
        'node': node_style,
        'scope': scope if scope is not None else node_style,
    }
    node['style_tags'] = with_tags


def parse(yaml_nodes, nodes):
    """Parse YAML node definitions and populate the nodes structure."""
    for node in yaml_nodes:
        node['label'] = node['id'][0]
        node['id'] = node['id'][1]
        key = node['id']
        if key in nodes.entities.keys():
            raise RuntimeError(f'Duplicate node id: {key}')

        gather('scope', node, nodes.must_exist)

        normalize_style(node)

        style = node['style']
        has_style_node = gather('node', style, nodes.must_exist)
        has_style_scope = gather('scope', style, nodes.must_exist)

        if has_style_node:
            nodes.styled.append(node)
            nodes.entities[key] = node
        elif has_style_scope:
            # the raw node is kept among the styled entities, the merged copy
            # provides the defaults of the module, the declarations of the node
            # itself remain visible in the raw one
            nodes.styled.append(node)
            nodes.entities[key] = merge_styles(default, node)
        else:
            nodes.entities[key] = merge_styles(default, node)


def get_substitutions(node, key='node'):
    """Get substitution values for the selected node or scope visualization."""
    substitutions = dict(node['substitutions'][key])
    style = node['style'][key]
    substitutions.update({
        'label': node['label'],
        'id': node['id'],
        'scope': node['scope'],
        'style': style
    })
    return substitutions


def get_nodes_by_tag(nodes, tag):
    """Get all nodes that have a specific tag."""
    selection = []
    for node in nodes.values():
        if tag in node['tags']:
            selection.append(node['id'])
    return set(selection)
