"""Module for generating graphviz diagrams using pydot."""

import copy
import os
import subprocess

import pydot

from . import graphviz_wrapping
from . import hh_node
from . import util


def get_attributes(node, extended_attrs, mode, node_name=None):
    graphviz = node['graphviz'][mode]
    substitutions = hh_node.get_substitutions(node, mode)
    style = node['style'][mode]

    # the label format of the node can be the default of the view, the
    # substitutions of the style declaring it are inherited, the substitutions
    # of the node take precedence
    view_substitutions = extended_attrs['substitutions'][mode]
    if view_substitutions:
        inherited = dict(view_substitutions)
        inherited.update(substitutions)
        substitutions = inherited

    attrs = dict(extended_attrs)
    if 'scope' == mode:
        # the scope defaults of the view are applied to the scope
        # visualization, the attributes of the node take precedence
        attrs.update(copy.deepcopy(extended_attrs['scope_defaults']))

    label_format = attrs['hh_label_format']
    attrs.update(copy.deepcopy(graphviz))
    if attrs.get('hh_label_format') is None:
        attrs['hh_label_format'] = label_format if label_format is not None else '{label}'

    if extended_attrs['expanded_from'] is not None:
        substitutions.update({'expanded_from': extended_attrs['expanded_from']})

    attrs['label'] = attrs['hh_label_format'].format(**substitutions)

    wrap_attrs = dict(extended_attrs['node_defaults'])
    wrap_attrs.update(attrs)
    auto_wrap = wrap_attrs.pop('hh_label_auto_wrap', False)
    attrs.pop('hh_label_auto_wrap', None)
    if graphviz_wrapping.needs_wrapping(
        auto_wrap,
        mode,
        wrap_attrs,
        substitutions['label'],
    ):
        attrs['label'] = graphviz_wrapping.wrap_label(
            attrs['label'],
            wrap_attrs,
            node_name if node_name is not None else node['id'],
            extended_attrs.get('graph_name', 'hiearch_label_width'),
        )

    # fix new line in html labels
    if graphviz_wrapping.is_html_label(attrs['label']):
        attrs['label'] = attrs['label'].replace("\n", "<br />")

    for attr in extended_attrs.keys():
        attrs.pop(attr, None)

    util.process_auto_colors(attrs, [
        node['id'],
        style,
        node['label']
    ])

    return attrs


def get_scope_attributes(node, extended_attrs):
    attrs = get_attributes(node, extended_attrs, 'scope')
    attrs['cluster'] = 'true'
    return attrs


def get_edge_attributes(edge):
    attrs = copy.deepcopy(edge['graphviz']['edge'])
    style = edge['style']['edge']

    for attr, label, fmt in zip(['taillabel', 'label', 'headlabel'], edge['label'], attrs['hh_label_format']):
        substitutions = dict(edge['substitutions']['edge'])
        substitutions.update({
            'label': label,
            'id': edge['id'],
            'node_in': edge['in'],
            'node_out': edge['out'],
            'style': style
        })

        formatted_label = fmt.format(**substitutions)
        if len(formatted_label) > 0:
            attrs[attr] = formatted_label

    if 'hh_label_format' in attrs:
        attrs.pop('hh_label_format')

    util.process_auto_colors(attrs, [
        edge['orig_in'],
        edge['orig_out'],
        style,
        edge['label']
    ])

    return attrs


def generate_tree(graph, tree, nodes, extended_attrs):
    if len(tree) > 0:
        for node_key, node_tuple in tree.items():
            node = nodes[node_key]

            if 0 == len(node_tuple['subtree']):
                graph.add_node(
                        pydot.Node(
                            node_tuple['key_path'],
                            **get_attributes(
                                node,
                                extended_attrs,
                                'node',
                                node_tuple['key_path'],
                            )))
            else:
                subgraph = pydot.Subgraph(
                        graph_name=node_tuple['key_path'],
                        **get_scope_attributes(node, extended_attrs))
                generate_tree(subgraph, node_tuple['subtree'], nodes, extended_attrs)
                graph.add_subgraph(subgraph)


class OutputConfig:
    def __init__(self, output_dir, temp_dir, fmt):
        self.output_dir = output_dir
        self.temp_dir = temp_dir
        self.fmt = fmt


def configure_graph(graph, view, graphviz, extended_attrs):
    if 'graph' in graphviz:
        util.process_auto_colors(graphviz['graph'], [view['id']])
        if 'hh_label_format' in graphviz['graph']:
            label_format = graphviz['graph'].pop('hh_label_format')
            extended_attrs['hh_label_format'] = label_format
            extended_attrs['scope_defaults']['hh_label_format'] = label_format
        extended_attrs['graph_defaults'].update(graphviz['graph'])
        for key, value in graphviz['graph'].items():
            graph.set(key, value)
    if 'node' in graphviz:
        util.process_auto_colors(graphviz['node'], [view['id']])
        if 'hh_label_format' in graphviz['node']:
            extended_attrs['hh_label_format'] = graphviz['node'].pop('hh_label_format')
        extended_attrs['node_defaults'].update(graphviz['node'])
        # normalize_graphviz() rejects direct view input; style-derived defaults
        # must not forward this internal flag to Graphviz.
        graphviz['node'].pop('hh_label_auto_wrap', None)
        graph.set_node_defaults(**graphviz['node'])
    if 'scope' in graphviz:
        util.process_auto_colors(graphviz['scope'], [view['id']])
        scope_defaults = dict(graphviz['scope'])
        if 'hh_label_format' in scope_defaults:
            extended_attrs['scope_defaults']['hh_label_format'] = scope_defaults.pop('hh_label_format')
        extended_attrs['scope_defaults'].update(scope_defaults)
    if 'edge' in graphviz:
        util.process_auto_colors(graphviz['edge'], [view['id']])
        graphviz['edge'].pop('hh_label_format', None)
        if graphviz['edge']:
            graph.set_edge_defaults(**graphviz['edge'])


def generate(output_config, view, nodes, copied_resources=None):
    output_dir = output_config.output_dir
    temp_dir = output_config.temp_dir
    fmt = output_config.fmt

    graph = pydot.Dot(graph_name=view['id'], graph_type='digraph')
    graph.set('newrank', 'true')

    # the groups of the view can be shared with its father or with the module
    # level default, they must not be mutated in place
    graphviz = copy.deepcopy(view['graphviz'])

    extended_attrs = {
        'graph_name': view['id'],
        'hh_label_format': '{label}',
        'expanded_from': view['expanded_from'],
        'graph_defaults': {},
        'node_defaults': {},
        'scope_defaults': {},
        'substitutions': copy.deepcopy(view.get('substitutions') or {'node': {}, 'scope': {}}),
    }

    configure_graph(graph, view, graphviz, extended_attrs)

    graph.set('compound', 'true')

    generate_tree(graph, view['tree'], nodes, extended_attrs)

    for edge_set in ['edges', 'custom_edges']:
        for edge in view[edge_set].values():
            # adjust edges that connect scopes: pick one non-scope child as the edge start/end
            # perform sorting of scoped nodes to avoid random placing
            edge_out = edge['out']
            while edge_out in view['scopes']:
                sorted_childs = list(view['scopes'][edge_out])
                sorted_childs.sort()
                edge_out = sorted_childs[0]
            if edge['out'] != edge_out:
                edge['graphviz']['edge']['ltail'] = min(view['node_key_paths'][edge['out']])
                edge['graphviz']['edge']['tailclip'] = 'false'  # workaround for bad angle of the arrow head

            edge_in = edge['in']
            while edge_in in view['scopes']:
                sorted_childs = list(view['scopes'][edge_in])
                sorted_childs.sort()
                edge_in = sorted_childs[0]
            if edge['in'] != edge_in:
                edge['graphviz']['edge']['lhead'] = min(view['node_key_paths'][edge['in']])
                edge['graphviz']['edge']['headclip'] = 'false'  # workaround for bad angle of the arrow head


            tail = ''
            head = ''
            best_match = -1

            for tail_candidate in view['node_key_paths'][edge_out]:
                for head_candidate in view['node_key_paths'][edge_in]:
                    current_match = len(os.path.commonprefix([tail_candidate, head_candidate]))
                    if current_match > best_match:
                        tail = tail_candidate
                        head = head_candidate
                        best_match = current_match

            graph.add_edge(pydot.Edge(tail, head, **get_edge_attributes(edge)))

    # Write the DOT file to the temporary directory
    dot_file_path = f'{temp_dir}/{view["id"]}.gv'
    graph.write(dot_file_path)

    # Copy resources to output directory for SVG format if output dir differs from temp dir
    # svg:cairo embeds graphics instead of linking, so copy is not necessary
    if fmt.startswith("svg") and fmt != "svg:cairo":
        if os.path.realpath(output_dir) != os.path.realpath(temp_dir):
            for resource in copied_resources:
                util.copy_resource(os.path.join(temp_dir, resource), output_dir)
        for resource in copied_resources:
            print(f'Copied resource: "{resource}"')

    # Call dot directly (pydot uses temporary dirs that dont play nice with inclusions)
    abs_output_file_path = os.path.abspath(f'{output_dir}/{view["id"]}.{fmt.split(":")[0].split("_")[0]}')

    cmd = ['dot', '-T' + fmt, '-o', abs_output_file_path, f'{view["id"]}.gv']
    subprocess.run(cmd, check=True, cwd=temp_dir)

