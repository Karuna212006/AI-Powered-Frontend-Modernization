# MCP Tools Specification (Planned for Phase 5)

> **Status:** Specification defined in Phase 0; runtime MCP modules will be implemented in Phase 5 (`packages/mcp-servers`) with strict Pydantic input/output schemas, project ownership checks, workflow identity validation, execution timeouts, and audit logging.

## Planned MCP Modules

1. **GitHub MCP** (`get_repository`, `get_branch`, `get_tree`, `get_file`, `create_branch`, `commit_changes`, `get_diff`, `create_pull_request`, `get_pull_request`)
2. **Repository Analysis MCP** (`detect_framework`, `list_components`, `get_component`, `get_props`, `find_usages`, `get_dependencies`, `find_tests`, `get_design_tokens`)
3. **Figma MCP** (`get_file`, `get_node`, `get_children`, `get_styles`, `get_variables`, `get_screenshot`)
4. **Transformation MCP** (`create_workspace`, `modify_component`, `create_component`, `run_codemod`, `validate_paths`, `get_diff`, `restore_snapshot`)
5. **Testing MCP** (`run_typecheck`, `run_lint`, `run_build`, `run_unit_tests`, `run_playwright`, `run_storybook`, `run_accessibility`, `capture_screenshot`)
6. **Review MCP** (`get_original_preview`, `get_modified_preview`, `compare_screenshots`, `generate_summary`, `get_validation_report`, `generate_pr_description`)

## Security Rules
- Unrestricted shell execution is never exposed through any MCP tool.
- GitHub App private keys and installation tokens are never passed to agents or sandbox containers.
