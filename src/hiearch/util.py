"""Utility functions for hiearch package."""

import copy
import hashlib
import os
import shutil
import sys


def copy_resource(resource_path, dest_dir):
    relative_path = os.path.basename(resource_path)
    dest_path = os.path.join(dest_dir, relative_path)
    os.makedirs(dest_dir, exist_ok=True)
    shutil.copy2(resource_path, dest_path)
    return relative_path


def generate_auto_color(seed_string):
    """Generate a deterministic random color based on a seed string.

    Args:
        seed_string: String to use as seed for color generation

    Returns:
        Hex color string in format '#rrggbb'
    """
    hash_object = hashlib.md5(seed_string.encode())
    hash_hex = hash_object.hexdigest()
    r = int(hash_hex[0:2], 16)
    g = int(hash_hex[2:4], 16)
    b = int(hash_hex[4:6], 16)
    return f'#{r:02x}{g:02x}{b:02x}'


def process_auto_colors(attrs, seed_data):
    """Replace 'auto' color values with deterministic generated colors.

    Every graphviz color attribute is named 'color' or ends with 'color',
    e.g. 'bgcolor' or 'fontcolor'.

    Args:
        attrs: Dictionary of attributes that may contain 'auto' colors
        seed_data: Data to use for generating deterministic seed strings

    Returns:
        Modified attrs dictionary with 'auto' replaced by generated colors
    """
    for attr, value in attrs.items():
        if value == 'auto' and attr.endswith('color'):
            seed_string = attr
            for seed in seed_data:
                if seed is None:
                    continue
                if isinstance(seed, list):
                    for item in seed:
                        seed_string += item
                    continue
                seed_string += seed
            attrs[attr] = generate_auto_color(seed_string)

    return attrs


label_format_keys = ('hh_label_format', 'node_label_format', 'scope_label_format')


def merge_dict_by_key(secondary, primary, key):
    if key in primary:
        tmp = dict(secondary[key])
        tmp.update(primary[key])
        primary[key] = tmp
    else:
        primary[key] = secondary[key]


def merge_style_result(secondary, primary, with_tags=True):
    """Merge common style attributes from secondary into primary."""
    result = dict(secondary)
    result.update(primary)

    # the style keys of the secondary describe its own inheritance and tag
    # propagation, they must not be propagated, otherwise an entity referencing
    # a style inherits the tag behavior of that style instead of using its own
    if 'style_tags' not in primary:
        result.pop('style_tags', None)
    if 'propagate_tags' not in primary:
        result.pop('propagate_tags', None)

    if 'tags' in result:
        result['tags'] = ensure_set(result['tags'])

    if not with_tags and 'tags' not in primary:
        # do not inherit tags and tags are not explicitly overriden -- reset to default
        result['tags'] = {'default'}

    return result


def referenced_style_attrs(key, style_id, entities, node_entities, edge_entities):
    """Get the attributes a key of a view style subsection merges into a view.

    The 'node' and 'scope' keys reference node styles, 'edge' references edge
    styles and 'view' references view styles. The 'node' key merges the node
    visualization of the style and the 'scope' key its scope visualization,
    a style declaring none contributes nothing. The 'edge' key merges the edge
    visualization of the style, the 'view' key merges every group of the
    graphviz section of the referenced view style.
    """
    if key in ('node', 'scope'):
        return node_entities[style_id]['graphviz'].get(key)

    if 'edge' == key:
        return edge_entities[style_id]['graphviz'].get('edge')

    style_graphviz = entities[style_id].get('graphviz')
    if not style_graphviz:
        return None
    return style_graphviz


def merge_view_style_subsection(entity, subsection, entities, node_entities=None, edge_entities=None):
    """Merge the styles referenced by a view style subsection.

    Every key of the subsection references a style, the attributes of the
    referenced style are merged into the group of the view named by the key,
    the attributes of the view take precedence over the referenced ones. The
    subsection replicates the deprecated subsections of the graphviz section
    of a view: a label format reaches the node default of the view through the
    'node' key, or through the deprecated node_label_format in the 'node' group
    of a style referenced by the 'view' key. The 'scope' group inherits every
    scope attribute, including its label format, while the 'edge' group does
    not support label formats.
    The substitutions of a style carrying such a format are inherited as well,
    the substitutions of the view take precedence.
    """
    groups = {
        'node': ('node',),
        'scope': ('scope',),
        'edge': ('edge',),
        'view': view_graphviz_groups,
    }
    graphviz = dict(entity.get('graphviz', {}))
    format_owners = {
        group: None
        for group in ('graph', 'node', 'scope')
        if 'hh_label_format' in graphviz.get(group, {})
    }

    for key, style_id in subsection.items():
        if style_id is None:
            continue

        attrs = referenced_style_attrs(key, style_id, entities, node_entities, edge_entities)
        if attrs is None:
            continue

        # the graphviz of the entity can be shared with its father or with the
        # module level default, it must not be mutated in place
        attrs = copy.deepcopy(attrs)
        if 'edge' == key:
            attrs.pop('hh_label_format', None)

        # the 'view' key contributes every group of the referenced style to
        # the group of the view of the same name, the other keys contribute
        # the attributes of the group named by the key
        for group in groups[key]:
            group_attrs = attrs.get(group) if 'view' == key else attrs
            if group_attrs is None:
                continue
            if group in ('graph', 'node', 'scope') and 'hh_label_format' in group_attrs and group not in format_owners:
                format_owners[group] = (key, style_id)
            if group in graphviz:
                group_attrs.update(graphviz[group])
            graphviz[group] = group_attrs

        entity['graphviz'] = graphviz

    # only the style supplying the surviving format contributes substitutions
    format_sources = {
        'node': format_owners.get('node', format_owners.get('graph')),
        'scope': format_owners.get('scope', format_owners.get('graph')),
    }
    substitutions = {
        mode: dict(entity.get('substitutions', {}).get(mode, {}))
        for mode in ('node', 'scope')
    }
    for mode, source in format_sources.items():
        if source is None:
            continue
        key, style_id = source
        style_entities = node_entities if key in ('node', 'scope') else entities
        inherited = style_entities[style_id].get('substitutions', {}).get(mode, {})
        if inherited:
            merged = dict(inherited)
            merged.update(substitutions[mode])
            substitutions[mode] = merged
    entity['substitutions'] = substitutions


def style_subsection(entity, entity_type, keys, notag_key):
    """Extract the style subsection of a node, edge or view.

    Returns the subsection and whether tags of the referenced styles are
    inherited, or None if the entity references a style without a subsection.
    The 'style_notag' shorthand references a style without a subsection, it
    is mapped onto the equivalent 'style' subsection with disabled tag
    inheritance, so that the callers handle a single representation.
    """
    style = entity.get('style')
    style_notag = entity.get('style_notag')

    if style is not None and style_notag is not None:
        raise RuntimeError(f'{entity_type} {entity["id"]} cannot have both style and style_notag attributes')

    if style is None and style_notag is None:
        return None

    if style_notag is not None:
        if notag_key is None:
            raise RuntimeError(f'{entity_type} {entity["id"]} does not support style_notag')
        if isinstance(style_notag, dict):
            raise RuntimeError(f'{entity_type} {entity["id"]} style_notag does not support subsections, use style with a tags: false subsection instead')
        return {notag_key: style_notag}, False

    if not isinstance(style, dict):
        return None

    spec = style

    unsupported = [key for key in spec if key not in keys]
    if unsupported:
        raise RuntimeError(f'{entity_type} {entity["id"]} style subsection does not support: {unsupported}')

    if not any(key in spec for key in keys if key != 'tags'):
        raise RuntimeError(f'{entity_type} {entity["id"]} style subsection does not reference a style')

    with_tags = spec.get('tags', True)
    if not isinstance(with_tags, bool):
        raise RuntimeError(f'{entity_type} {entity["id"]} style subsection tags must be a boolean')

    return spec, with_tags


def has_style(entity):
    """Check if an entity references any style."""
    return any(style is not None for style in entity.get('style', {}).values())


def referenced_style(entity, key='node'):
    """Get a style referenced by an entity through a style map key."""
    return entity.get('style', {}).get(key)


def is_style_root(entity, is_view=False, style_key='node'):
    """Check if an entity does not inherit a style."""
    if is_view:
        return not has_style(entity)
    return referenced_style(entity, style_key) is None


def is_style_ready(entity, applied, is_view=False, style_key='node'):
    """Check if an entity is resolved and can be inherited from.

    An entity is resolved once the loop of apply_styles has applied it, or
    when it references no style at all, in which case its attributes are final
    since parsing.
    """
    if entity['id'] in applied:
        return True
    return is_style_root(entity, is_view, style_key) and referenced_style(entity, 'scope') is None


def is_subsection_style_ready(key, style_id, entities, node_entities, edge_entities, *, applied):
    """Check if a style referenced by a view style subsection is resolved.

    Node and edge styles are resolved before the views, view styles are
    resolved by the loop of apply_styles itself.
    """
    if style_id is None:
        return True
    if key in ('node', 'scope') and style_id in node_entities:
        return True
    if 'edge' == key and style_id in edge_entities:
        return True
    father = entities.get(style_id)
    return father is None or is_style_root(father, True) or father['id'] in applied


def apply_scope_style(entity, scope_father, own_attrs, with_tags):
    scope_attrs = dict(scope_father['graphviz']['scope'])
    scope_attrs.update(own_attrs['graphviz']['scope'])
    entity['graphviz']['scope'] = scope_attrs

    scope_substitutions = dict(scope_father['substitutions']['scope'])
    scope_substitutions.update(own_attrs['substitutions']['scope'])
    entity['substitutions']['scope'] = scope_substitutions

    # the tags of the scope style are inherited, the own tags
    # of the entity take precedence over the inherited ones
    if with_tags and 'tags' in scope_father and 'tags' not in entity:
        entity['tags'] = ensure_set(entity.get('tags', set())) | set(scope_father['tags'])


def apply_styles(styled_entities, entities, is_view=False, *, style_merger, node_entities=None, edge_entities=None, style_key='node'):
    """Apply styles from styled entities to the main entities."""
    size = len(styled_entities)
    nodes_style_applied = set()
    node_entities = {} if node_entities is None else node_entities
    edge_entities = {} if edge_entities is None else edge_entities

    while size > 0:
        index = 0
        size_copy = copy.deepcopy(size)
        while index < size:
            entity = styled_entities[index]
            with_tags = entity.get('style_tags', True)
            father_entity = None
            view_style_subsection = None
            if is_view:
                view_style_subsection = entity.get('style')
                father_style = view_style_subsection.get('view') if view_style_subsection else None
            else:
                father_style = referenced_style(entity, style_key)
            if father_style is not None:
                father_entity = entities[father_style]

            # views have no scope visualization
            scope_style = None if is_view else referenced_style(entity, 'scope')

            father_ready = father_entity is None or is_style_ready(
                father_entity, nodes_style_applied, is_view, style_key)
            # the scope visualization of an entity is resolved together with
            # its node visualization, so the scope style is ready as soon as
            # its node visualization is
            scope_ready = scope_style is None or is_style_ready(entities[scope_style], nodes_style_applied)
            subsection_ready = view_style_subsection is None or all(
                is_subsection_style_ready(
                    key, style_id, entities, node_entities, edge_entities, applied=nodes_style_applied)
                for key, style_id in view_style_subsection.items())

            if father_ready and scope_ready and subsection_ready:
                key = entity['id']
                own_attrs = {
                    attribute: entity.get(attribute)
                    for attribute in ('graphviz', 'substitutions')
                }
                father_with_tags = with_tags and (
                    is_view or style_key == 'edge' or father_entity is None
                    or father_entity.get('propagate_tags', True))
                if father_entity is not None:
                    if is_view:
                        graphviz = copy.deepcopy(entities[key].get('graphviz'))
                        substitutions = copy.deepcopy(entities[key].get('substitutions'))
                        nodes = copy.deepcopy(entities[key].get('nodes'))
                        entities[key] = style_merger(father_entity, entity, father_with_tags)
                        entities[key]['graphviz'] = graphviz
                        entities[key]['substitutions'] = substitutions
                        entities[key]['nodes'] = nodes
                    else:
                        entities[key] = style_merger(father_entity, entity, father_with_tags)
                if view_style_subsection is not None:
                    merge_view_style_subsection(
                        entities[key], view_style_subsection, entities, node_entities, edge_entities)
                    view_style = view_style_subsection.get('view')
                    if with_tags and view_style is not None and 'tags' not in entity and 'tags' in entities[view_style]:
                        entities[key]['tags'] = ensure_set(entities[key].get('tags', set())) | set(entities[view_style]['tags'])
                    if with_tags and view_style is not None and 'edge_tags' not in entity and 'edge_tags' in entities[view_style]:
                        entities[key]['edge_tags'] = ensure_set(entities[key].get('edge_tags', set())) | set(entities[view_style]['edge_tags'])
                nodes_style_applied.add(key)

                if scope_style is not None:
                    scope_with_tags = with_tags and entities[scope_style].get('propagate_tags', True)
                    apply_scope_style(entities[key], entities[scope_style], own_attrs, scope_with_tags)

                styled_entities[index], styled_entities[size - 1] = styled_entities[size - 1], styled_entities[index]
                size -= 1
            else:
                index += 1
        if size_copy == size:
            raise RuntimeError(f'Style cycle detected: {styled_entities[0:size]}')


def check_key_existence(keys, dictionary, data_type):
    """Check if all keys exist in the dictionary, raising an error if not."""
    for key in keys:
        if key not in dictionary.keys():
            raise RuntimeError(f'Missing {data_type} id: {key}')


def ensure_set(value):
    if isinstance(value, set):
        return set(value)
    if isinstance(value, list):
        return set(value)
    return {value}


def collect_style_ancestors(style, entities, style_key='node'):
    visited = set()
    current = style
    while current is not None and current not in visited:
        entity = entities.get(current)
        if (entity is not None and style_key in ('node', 'scope')
                and not entity.get('propagate_tags', True)):
            break
        visited.add(current)
        current = referenced_style(entity, style_key) if entity is not None else None
    return visited


deprecated_keys = {
    'label_format': "use 'hh_label_format' instead",
    'node_label_format': "use 'hh_label_format' instead",
    'scope_label_format': "use 'hh_label_format' instead",
}

# the graphviz section of a view declares graph settings, the subsections
# grouping the settings per graphviz group are deprecated
view_graphviz_groups = ('graph', 'node', 'scope', 'edge')

view_graphviz_deprecated_keys = {
    'graphviz.graph': "declare graph settings directly in the graphviz section",
    'graphviz.node': "views support graph settings only",
    'graphviz.scope': "views support graph settings only",
    'graphviz.edge': "views support graph settings only",
}


def collect_deprecated_graphviz_groups(graphviz, used):
    for group, group_value in graphviz.items():
        if group in view_graphviz_groups and isinstance(group_value, dict):
            used.add(f'graphviz.{group}')


def collect_deprecated_keys(data, used, in_views=False):
    pending = [(data, in_views)]
    visited = set()
    while pending:
        current, current_in_views = pending.pop()
        if not isinstance(current, (dict, list)):
            continue
        state = (id(current), current_in_views)
        if state in visited:
            continue
        visited.add(state)
        if isinstance(current, dict):
            for key, value in current.items():
                if key in deprecated_keys:
                    used.add(key)
                if 'substitutions' == key:
                    continue
                if current_in_views and 'graphviz' == key and isinstance(value, dict):
                    collect_deprecated_graphviz_groups(value, used)
                pending.append((value, current_in_views or 'views' == key))
        else:
            for item in current:
                pending.append((item, current_in_views))


def check_deprecated(data, filename):
    """Print a warning for every deprecated key used in an input file."""
    used = set()
    collect_deprecated_keys(data, used)
    for key in sorted(used):
        message = deprecated_keys.get(key)
        if message is None:
            message = view_graphviz_deprecated_keys[key]
        print(f'Warning: {filename}: "{key}" is deprecated, {message}', file=sys.stderr)

