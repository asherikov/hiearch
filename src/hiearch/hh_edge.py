from . import util


default = {
    'link': ['', ''],
    'style': {'edge': None},
    'graphviz': {'edge': {}},
    'label': [],
    'substitutions': {'edge': {}},
    'tags': {'default'},
    # should never change after initialization
    'orig_in': None,
    'orig_out': None,
    # overriden
    'id': None,
    'in': None,
    'out': None,
}


def generate_id(edge):
    edge['id'] = f'{edge["out"]}.{edge["in"]}'


def get_style_key(style):
    if isinstance(style, list):
        return f'{style[0]}.{style[1]}'
    return style


def normalize_style(edge):
    """Normalize style specification of an edge in place.

    The style specification is mapped onto the internal representation:
    'style' references the style of the edge through its 'edge' key and
    'style_tags' declares whether the tags of the referenced style are
    inherited.

    'style' accepts either a style id or a subsection with 'edge' and 'tags'
    keys, the 'style_notag' shorthand accepts a style id without a subsection
    and never inherits the tags of the referenced style. The deprecated
    label_format is normalized to hh_label_format.
    """
    substitutions = edge.get('substitutions')
    if substitutions is None:
        edge['substitutions'] = {'edge': {}}
    else:
        edge['substitutions'] = {'edge': dict(substitutions)}

    graphviz = edge.get('graphviz')
    if graphviz is None:
        edge['graphviz'] = {'edge': {}}
    else:
        graphviz = dict(graphviz)
        if 'label_format' in graphviz:
            graphviz['hh_label_format'] = graphviz.pop('label_format')
        edge['graphviz'] = {'edge': graphviz}

    subsection = util.style_subsection(edge, 'Edge', ['edge', 'tags'], 'edge')

    edge.pop('style_notag', None)
    if subsection is None:
        # a plain style reference styles the edge
        style = edge.pop('style', None)
        edge['style'] = {'edge': style}
        if style is None:
            return
        edge['style_tags'] = True
        return

    spec, with_tags = subsection

    edge.pop('style', None)
    edge['style'] = {'edge': spec.get('edge')}
    edge['style_tags'] = with_tags


def merge_styles(secondary, primary, with_tags=True):
    if 'graphviz' in secondary:
        if 'edge' in secondary['substitutions']:
            util.merge_dict_by_key(secondary['substitutions'], primary.setdefault('substitutions', {}), 'edge')

        primary_graphviz = primary.setdefault('graphviz', {})
        if 'edge' in secondary['graphviz']:
            util.merge_dict_by_key(secondary['graphviz'], primary_graphviz, 'edge')

    return util.merge_style_result(secondary, primary, with_tags)


def parse(yaml_edges, edges, must_exist_nodes):
    for edge in yaml_edges:
        edge['in'] = edge['link'][1]
        edge['out'] = edge['link'][0]
        edge['orig_in'] = edge['in']
        edge['orig_out'] = edge['out']
        if len(edge['link']) > 2:
            edge['id'] = edge['link'][2]
        else:
            generate_id(edge)

        key = edge['id']

        if key in edges.entities.keys():
            raise RuntimeError(f'Duplicate edge id: {key}')

        must_exist_nodes.add(edge['in'])
        must_exist_nodes.add(edge['out'])

        normalize_style(edge)

        style = edge['style']['edge']
        if style is not None:
            style = get_style_key(style)
            edge['style']['edge'] = style
            edges.must_exist.add(style)
            edges.styled.append(edge)
            edges.entities[key] = edge
        else:
            edges.entities[key] = merge_styles(default, edge)


def postprocess(edges):
    util.check_key_existence(edges.must_exist, edges.entities, 'edge')
    util.apply_styles(edges.styled, edges.entities, style_merger=merge_styles, style_key='edge')


    for edge in edges.entities.values():
        if not isinstance(edge['tags'], set):
            edge['tags'] = util.ensure_set(edge['tags'])
        if isinstance(edge['label'], str):
            edge['label'] = ['', edge['label'], '']
        graphviz = edge['graphviz']['edge']
        if 'hh_label_format' in graphviz:
            if isinstance(graphviz['hh_label_format'], str):
                graphviz['hh_label_format'] = ['{label}', graphviz['hh_label_format'], '{label}']
            if len(edge['label']) == 0:
                edge['label'] = ['', '', '']
        else:
            graphviz['hh_label_format'] = ['{label}', '{label}', '{label}']

        style = edge['style']['edge']
        if style is not None and edge.get('style_tags', True):
            for ancestor in util.collect_style_ancestors(
                    style, edges.entities, 'edge'):
                edge['tags'].add(f'hh:style:{ancestor}')


def get_edges_by_tags(edges, tags):
    selection = {}
    for key, edge in edges.items():
        if tags.intersection(edge['tags']):
            selection[key] = edge
    return selection
