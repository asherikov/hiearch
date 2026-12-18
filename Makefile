PROJECT_NAME=hiearch

APT_INSTALL=sudo apt install -y --no-install-recommends
# DEB_PYTHON_INSTALL_LAYOUT fixes UNKNOWN -> https://github.com/pypa/setuptools/issues/3269
export DEB_PYTHON_INSTALL_LAYOUT=deb_system
export PYTHONDONTWRITEBYTECODE=1

CURRENT_DIR=$(shell pwd)
DIAGRAMS_RESOURCES=$(shell find ${HOME} ${PIPX_HOME} ${PIPX_GLOBAL_HOME} -ipath "*/resources/alibabacloud" | head -1 | xargs -I {} dirname {})
BUILD_DIR?=${CURRENT_DIR}/build
TEST_DIR?=${CURRENT_DIR}/test
TEST_NOT=
FORMAT?=svg
ARGS?=

.DEFAULT:
	${MAKE} test_generic TEST=$@

test_generic:
	@echo "Testing ${TEST}..."
	mkdir -p ${BUILD_DIR}/${TEST}
	cp ${TEST_DIR}/${TEST}/icon*.svg ${BUILD_DIR}/${TEST}/ || true
	cd ${TEST_DIR}/${TEST}/; ${TEST_NOT} (find ./ -iname "*.yaml" -or -iname "*.dot" | xargs hiearch ${ARGS} -f ${FORMAT} -r ${DIAGRAMS_RESOURCES} -o ${BUILD_DIR}/${TEST})
	# TODO awkward and fragile
	find ${BUILD_DIR}/${TEST}/ -iname '*.gv' | sort | xargs --no-run-if-empty -I {} sh -c "sort {} | sed '/^[[:space:]]*$$/d' | md5sum && basename '{}'" >> ${BUILD_DIR}/${TEST}/checksum.build
	find ${TEST_DIR}/${TEST}/ -iname '*.gv' | sort | xargs --no-run-if-empty -I {} sh -c "sort {} | sed '/^[[:space:]]*$$/d' | md5sum && basename '{}'" >> ${BUILD_DIR}/${TEST}/checksum.test
	${TEST_NOT} test -s "${BUILD_DIR}/${TEST}/checksum.build" && cmp ${BUILD_DIR}/${TEST}/checksum.build ${BUILD_DIR}/${TEST}/checksum.test
	${TEST_NOT} (cd ${BUILD_DIR}/${TEST}/ && ls *.${FORMAT} && ls *.gv | sed 's/\.gv//' | xargs --no-run-if-empty -I {} test -f {}.${FORMAT})

31_temp_dir:
	mkdir -p ${BUILD_DIR}/$@ ${BUILD_DIR}/$@/temp
	cd ${TEST_DIR}/$@/; hiearch -f ${FORMAT} -o ${BUILD_DIR}/$@ -t ${BUILD_DIR}/$@/temp input.yaml
	test -f "${BUILD_DIR}/$@/simple_view.svg"
	test -f "${BUILD_DIR}/$@/temp/simple_view.gv"
	test ! -f "${BUILD_DIR}/$@/simple_view.gv"

35_skill_install:
	mkdir -p ${BUILD_DIR}/$@
	rm -rf ${BUILD_DIR}/$@/
	hiearch --install-skill ${BUILD_DIR}/$@/
	test -d "${BUILD_DIR}/$@/hiearch"
	test -f "${BUILD_DIR}/$@/hiearch/SKILL.md"
	HOME=${BUILD_DIR}/$@/home hiearch --install-skill
	test -f "${BUILD_DIR}/$@/home/.qwen/skills/hiearch/SKILL.md"

36_list_styles:
	mkdir -p ${BUILD_DIR}/$@
	hiearch --list-styles > ${BUILD_DIR}/$@/output.txt
	test $$(wc -l < ${BUILD_DIR}/$@/output.txt) -ge 20

37_styles_selection:
	mkdir -p ${BUILD_DIR}/$@/state_machine ${BUILD_DIR}/$@/use_case ${BUILD_DIR}/$@/fail ${BUILD_DIR}/$@/variant
	# Test state_machine style selection using existing test input
	cd ${TEST_DIR}/16_state_machine/; hiearch -s state_machine -o ${BUILD_DIR}/$@/state_machine example.yaml
	test -f "${BUILD_DIR}/$@/state_machine/state_machine_example.svg"
	test -f "${BUILD_DIR}/$@/state_machine/state_machine_style_nodes.svg"
	# Test use_case style selection using existing test input
	cd ${TEST_DIR}/17_use_case/; hiearch -s use_case -o ${BUILD_DIR}/$@/use_case example.yaml
	test -f "${BUILD_DIR}/$@/use_case/use_case_example.svg"
	test -f "${BUILD_DIR}/$@/use_case/use_case_style_nodes.svg"
	# Test that diagram generation fails if required style is not selected
	! (cd ${TEST_DIR}/16_state_machine/; hiearch -s diagrams_* -o ${BUILD_DIR}/$@/fail example.yaml)
	# Test variant selection - selecting specific variant with required styles should work
	cd ${TEST_DIR}/34_diagrams_style/; hiearch -s "hiearch_diagrams-0_vertical,diagrams_aws,diagrams_generic,diagrams_onprem" -r ${DIAGRAMS_RESOURCES} -o ${BUILD_DIR}/$@/variant input.yaml
	test -f "${BUILD_DIR}/$@/variant/cloud_architecture.svg"
	# Test that selecting conflicting variants fails
	! (cd ${TEST_DIR}/34_diagrams_style/; hiearch -s "hiearch_diagrams-0_vertical,hiearch_diagrams-1_horizontal" -o ${BUILD_DIR}/$@/variant_fail input.yaml)

60_style_subsection_validation:
	${MAKE} stderr_validation TEST=$@ LAUNCH_PREFIX=!

82_auto_wrap_validation:
	${MAKE} stderr_validation TEST=$@ LAUNCH_PREFIX=!

71_deprecation_warnings:
	${MAKE} stderr_validation TEST=$@ LAUNCH_PREFIX=

stderr_validation:
	@mkdir -p ${BUILD_DIR}/${TEST}
	@set -e; \
	for input in ${TEST_DIR}/${TEST}/*.yaml; do \
		name=`basename $${input} .yaml`; \
		mkdir -p ${BUILD_DIR}/${TEST}/$${name}; \
		${LAUNCH_PREFIX} hiearch -f ${FORMAT} -o ${BUILD_DIR}/${TEST}/$${name} $${input} >${BUILD_DIR}/${TEST}/$${name}.stdout 2>${BUILD_DIR}/${TEST}/$${name}.stderr || exit 1; \
		expected_file="${TEST_DIR}/${TEST}/$${name}.yaml.expected"; \
		test -s "$${expected_file}"; \
		grep -F -o -f "$${expected_file}" ${BUILD_DIR}/${TEST}/$${name}.stderr 2>/dev/null | cmp -s "$${expected_file}" -; \
	done

38_diagrams_horizontal:
	${MAKE} test_generic TEST=$@ ARGS="-s "hiearch_diagrams-1_horizontal,diagrams_aws,diagrams_generic""

venv: builddir
	python3 -m venv ${BUILD_DIR}/venv

venv_test: clean
	${MAKE} venv
	/bin/sh -c ". ${BUILD_DIR}/venv/bin/activate && pip install . && ${MAKE} test"

venv_test_quick:
	rm -rf build/${TEST}/*
	/bin/sh -c ". ${BUILD_DIR}/venv/bin/activate && pip install . && ${MAKE} ${TEST}"

test:
	@${MAKE} \
		01_basic 02_default_view 03_default_view_split 06_multiscope \
		07_trivial 08_node_realations 09_tags 10_minimal \
		11_neighbors 12_view_style 13_edge_labels 14_edge_style \
		15_formatted_labels 16_state_machine 17_use_case 18_style_notag \
		22_style_notag_tag_inheritance 23_expand \
		25_dot_input 26_colcon 27_formatted_labels_view 28_colcon_expand \
		29_recursive_all 30_expand_recursive_all 31_temp_dir 32_subgraph_edge \
		33_auto_color 34_diagrams_style 39_activity_diagram 40_scopes \
		42_scope_edges_bidir 44_scope_edges_deep 45_scope_edges_mixed \
		46_scope_edges_direct 47_scope_edges_partial 48_scope_edges_nesting \
		49_scope_edges_duplicate 50_edge_tags 52_edge_style_notag 53_autotag \
		54_style_notag_intermediate 55_dot_input_quotes \
		61_advanced_node_styles 62_edge_style_subsection 63_view_style_subsection \
		65_state_machine_style_subsection 66_use_case_style_subsection \
		67_diagrams_style_subsection 68_activity_diagram_style_subsection \
		69_diagrams_node_modes 70_view_graphviz_scalar_group 72_label_format_icons \
		73_node_style_map \
		74_auto_color_coverage 75_formatted_node_labels 76_advanced_node_styles \
		77_edge_style_subsection 78_legend 79_all_parents 80_tag_propagation_disable 81_automatic_line_breaks \
		83_newrank_default || (echo "Failure!" && false)
	@${MAKE} TEST_NOT=! 04_node_cycle 05_style_cycle 19_style_notag_cycle \
		20_mixed_style_cycle 24_expand_validation || (echo "Failure!" && false)
	@${MAKE} 35_skill_install 36_list_styles 37_styles_selection 38_diagrams_horizontal \
		60_style_subsection_validation 71_deprecation_warnings 82_auto_wrap_validation || (echo "Failure!" && false)
	@echo "Success!"

clean:
	rm -Rf .pytest_cache
	rm -Rf ${BUILD_DIR}
	rm -Rf dist
	find ./ -name "__pycache__" | xargs rm -Rf

builddir:
	mkdir -p ${BUILD_DIR}

install:
	pipx install --force ./
	#${MAKE} clean

install_edit:
	pipx install --force --editable ./
	${MAKE} clean

# https://packaging.python.org/en/latest/tutorials/packaging-projects/
install_release_deps:
	sudo apt install pipx python3-build python3-packaging
	# apt twine does not work https://github.com/pypi/warehouse/issues/15611
	pipx install twine

upload_testpypi:
	rm -Rf dist
	python3 -m build
	twine upload --verbose --repository testpypi dist/*

upload_pypi:
	rm -Rf dist
	python3 -m build
	twine upload --verbose dist/*

uninstall: clean
	pipx uninstall ${PROJECT_NAME}

reinstall:
	${MAKE}	uninstall
	${MAKE} install

spell:
	hunspell README.md
	hunspell generators/hiearch_dinit/README.md

install_deps_apt:
	${APT_INSTALL} graphviz
	pipx install diagrams

install_deps_apt_focal:
	${APT_INSTALL} python3 python3-venv python3-pip

svg2png:
	find ${DIR} -iname "*.svg" | sed -e "s/\.svg$$//" | xargs -I {} sh -c "rsvg-convert {}.svg --format=png --output={}.png"

fmt:
	${MAKE} fmt_md FILE=README.md
	${MAKE} fmt_md FILE=generators/hiearch_dinit/README.md

fmt_md:
	cp ${FILE} ${FILE}.back
	sed '/^Introduction$$/,$$!d' ${FILE}.back > ${FILE}
	pandoc --standalone --columns=80 --markdown-headings=setext --tab-stop=2 --to=gfm --toc --toc-depth=2 ${FILE} -o ${FILE}.fmt
	mv ${FILE}.fmt ${FILE}


.PHONY: test

# https://packaging.python.org/en/latest/tutorials/packaging-projects/
