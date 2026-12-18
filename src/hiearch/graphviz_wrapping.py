import bisect
import functools
import json
import re
import subprocess

import pydot


_POINTS_PER_INCH = 72
_PROBE_WINDOW = 4
_NAME_ESCAPE = re.compile(r'(?<!\\)(?:\\\\)*\\[NG]')
_LABEL_LINE_BREAK = re.compile(
    r'\n|(?<!\\)(?:\\\\)*(?P<break>\\[nlr])'
)
_MEASUREMENT_NODE_NAME = 'hiearch_label_width_node'
_MEASUREMENT_GRAPH_NAME = 'hiearch_label_width'


def _split_label_lines(label):
    lines = []
    line_breaks = []
    start = 0
    for match in _LABEL_LINE_BREAK.finditer(label):
        line_break = match.group('break')
        if line_break is None:
            lines.append(label[start:match.start()])
            line_break = '\n'
        else:
            lines.append(label[start:match.start('break')])
        line_breaks.append(line_break)
        start = match.end()
    lines.append(label[start:])
    return lines, line_breaks


def _quote_dot_string(value):
    def escape_quote(match):
        backslashes = match.group(1)
        return backslashes + '\\' * (1 + len(backslashes) % 2) + '"'

    value = value.replace('\r', '\\r').replace('\n', '\\n')
    value = re.sub(r'(\\*)"', escape_quote, value)
    trailing_backslashes = len(value) - len(value.rstrip('\\'))
    if trailing_backslashes % 2:
        value += '\\'
    return f'"{value}"'


def is_html_label(label):
    return len(label) > 2 and label[0] == '<' and label[-1] == '>'


@functools.lru_cache(maxsize=1024)
def _measure_text_widths(
    texts,
    fontname,
    fontsize,
    node_name='node',
    graph_name='hiearch_label_width',
):
    graphs = []
    for text in texts:
        graph = pydot.Dot(graph_name=graph_name, graph_type='digraph')
        graph.set_node_defaults(
            shape='plaintext',
            width='0',
            margin='0',
            fontname=fontname,
            fontsize=fontsize,
        )
        graph.add_node(pydot.Node(node_name, label=_quote_dot_string(text)))
        graphs.append(graph.to_string())

    # Separate graphs let \N and \G use the final names while sharing one dot run.
    result = subprocess.run(
        ['dot', '-Tjson'],
        input='\n'.join(graphs),
        text=True,
        stdout=subprocess.PIPE,
        check=True,
    )
    # Graphviz emits one JSON object per input graph, not a JSON array.
    decoder = json.JSONDecoder()
    output = result.stdout
    position = 0
    widths = []
    while position < len(output):
        while position < len(output) and output[position].isspace():
            position += 1
        if position == len(output):
            break
        graph, position = decoder.raw_decode(output, position)
        widths.extend(
            float(item['width']) * _POINTS_PER_INCH
            for item in graph.get('objects', [])
            if 'width' in item
        )
    return tuple(widths)


def _wrap_line(
    line,
    available_width,
    fontname,
    fontsize,
    *,
    node_name='node',
    graph_name='hiearch_label_width',
):
    line = line.lstrip(' \t')
    if not line or not re.search(r'[ \t]', line):
        return line

    whitespace = list(re.finditer(r'[ \t]+', line))
    ends = [match.start() for match in whitespace]
    ends.append(len(line))

    # Only active \N and \G substitutions make widths identity-dependent.
    if _NAME_ESCAPE.search(line):
        measurement_node_name = node_name
        measurement_graph_name = graph_name
    else:
        measurement_node_name = _MEASUREMENT_NODE_NAME
        measurement_graph_name = _MEASUREMENT_GRAPH_NAME

    measured_widths = {}

    def measure(texts):
        texts = tuple(texts)
        missing = tuple(
            dict.fromkeys(
                text for text in texts if text not in measured_widths
            )
        )
        if missing:
            # Measure prefixes rather than summing word widths: whitespace and
            # font-dependent glyph spacing make individual widths non-additive.
            widths = _measure_text_widths(
                missing,
                fontname,
                fontsize,
                measurement_node_name,
                measurement_graph_name,
            )
            measured_widths.update(zip(missing, widths))
        return tuple(measured_widths[text] for text in texts)

    # Batch initial probes for every possible line start into one dot run.
    starts = [0]
    starts.extend(
        match.end() for match in whitespace if match.end() < len(line)
    )
    prefetch = []
    for start_position in starts:
        first_boundary = bisect.bisect_right(ends, start_position)
        probe_end = min(first_boundary + _PROBE_WINDOW, len(ends))
        prefetch.extend(
            line[start_position:ends[index]]
            for index in range(first_boundary, probe_end)
        )
    measure(prefetch)

    wrapped = []
    start = 0
    boundary_index = 0
    while start < len(line):
        remaining = line[start:]
        while (
            boundary_index < len(ends) - 1
            and ends[boundary_index] <= start
        ):
            boundary_index += 1

        if boundary_index == len(ends) - 1 and (
            re.search(r'[ \t]+', remaining) is None
            or measure((remaining,))[0] <= available_width
        ):
            wrapped.append(remaining)
            break

        fitting_index = None
        high = None
        if boundary_index < len(ends) - 1:
            probe_end = min(boundary_index + _PROBE_WINDOW, len(ends))
            widths = measure(
                line[start:ends[index]]
                for index in range(boundary_index, probe_end)
            )
            for index, width in zip(
                range(boundary_index, probe_end),
                widths,
            ):
                if width <= available_width:
                    fitting_index = index
                else:
                    high = index
                    break

            if fitting_index is not None and high is None:
                if fitting_index == len(ends) - 1:
                    wrapped.append(remaining)
                    break
                if measure((remaining,))[0] <= available_width:
                    wrapped.append(remaining)
                    break

                high = len(ends) - 1
                measure(
                    line[start:ends[index]]
                    for index in range(fitting_index + 1, high)
                )
                while high - fitting_index > 1:
                    middle = (fitting_index + high) // 2
                    if (
                        measured_widths[line[start:ends[middle]]]
                        <= available_width
                    ):
                        fitting_index = middle
                    else:
                        high = middle

        if fitting_index is None:
            match = re.search(r'[ \t]+', remaining)
            text = remaining[:match.start()]
        else:
            text = line[start:ends[fitting_index]]

        wrapped.append(text)
        start += len(text)
        while start < len(line) and line[start] in ' \t':
            start += 1

    return '\n'.join(wrapped)


def wrap_label(
    label,
    attrs,
    node_name='node',
    graph_name='hiearch_label_width',
):
    try:
        width = float(attrs.get('width'))
        margin = float(str(attrs.get('margin', '0.11,0.055')).split(',', maxsplit=1)[0])
    except (TypeError, ValueError):
        return label

    available_width = (width - 2 * margin) * _POINTS_PER_INCH
    if available_width <= 0:
        return label

    fontname = str(attrs.get('fontname', 'Times-Roman'))
    fontsize = str(attrs.get('fontsize', 14))
    lines, line_breaks = _split_label_lines(label)
    wrapped = []
    for index, line in enumerate(lines):
        wrapped.append(
            _wrap_line(
                line,
                available_width,
                fontname,
                fontsize,
                node_name=node_name,
                graph_name=graph_name,
            )
        )
        if index < len(line_breaks):
            wrapped.append(line_breaks[index])
    return ''.join(wrapped)


def needs_wrapping(value, mode, attrs, label):
    if (
        mode != 'node'
        or 'width' not in attrs
        or attrs.get('shape') in ('record', 'Mrecord')
    ):
        return False
    if not isinstance(value, bool):
        raise RuntimeError(f'hh_label_auto_wrap must be a boolean: {value!r}')
    return (
        value
        and not is_html_label(str(attrs['hh_label_format']))
        and not is_html_label(str(label))
        and not is_html_label(attrs['label'])
    )
