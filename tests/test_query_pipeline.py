"""Unit tests for the SQL Query Pipeline execution simulator."""

import pytest
from core.query_pipeline import simulate_query_pipeline, PRESET_QUERIES, CANONICAL_EMP_DATASET


def test_preset_queries_simulate_successfully():
    """All preset queries should execute without error and return expected steps."""
    for p in PRESET_QUERIES:
        res = simulate_query_pipeline(p["sql"])
        assert res["total_steps"] >= 3
        assert len(res["steps"]) == res["total_steps"]
        assert res["steps"][0]["clause"] == "FROM"
        assert res["final_row_count"] > 0
        assert "┌" in res["final_ascii_table"]


def test_where_clause_filters_tuples():
    """WHERE clause must accurately filter rows and populate status."""
    sql = "SELECT emp_name, salary FROM emp WHERE salary >= 70000;"
    res = simulate_query_pipeline(sql)
    # Expected salaries >= 70000: Aditi Rao (75000), Priya Nair (95000), Sneha Roy (72000) -> 3 rows
    assert res["final_row_count"] == 3
    where_step = next(s for s in res["steps"] if s["clause"] == "WHERE")
    assert where_step["output_count"] == 3
    assert where_step["input_count"] == 8


def test_group_by_having_pipeline():
    """GROUP BY and HAVING steps must correctly partition and filter groups."""
    sql = "SELECT dept, COUNT(*) AS cnt FROM emp GROUP BY dept HAVING COUNT(*) >= 2;"
    res = simulate_query_pipeline(sql)
    clauses = [s["clause"] for s in res["steps"]]
    assert clauses == ["FROM", "GROUP BY", "HAVING", "SELECT"]
    # Depts with >= 2 emps: Engineering (3), Marketing (2), Sales (2) -> 3 groups
    assert res["final_row_count"] == 3


def test_order_by_and_limit():
    """ORDER BY and LIMIT must sort and slice output cardinality."""
    sql = "SELECT emp_name, salary FROM emp ORDER BY salary DESC LIMIT 2;"
    res = simulate_query_pipeline(sql)
    assert res["final_row_count"] == 2
    # Top 2 salaries should be 95000 and 75000
    top_salaries = [r["salary"] for r in res["steps"][-1]["rows"]]
    assert top_salaries == [95000, 75000]


def test_invalid_query_raises_syntax_error():
    """Unsupported or malformed queries should raise ValueError."""
    with pytest.raises(ValueError) as exc:
        simulate_query_pipeline("DROP TABLE emp;")
    assert "SELECT" in str(exc.value)

    with pytest.raises(ValueError):
        simulate_query_pipeline("SELECT FROM broken WHERE;")


def test_delete_update_insert_simulate_successfully():
    """DELETE, UPDATE, and INSERT statements should simulate cleanly."""
    del_res = simulate_query_pipeline("DELETE FROM users WHERE id = 1;")
    assert del_res["steps"][0]["clause"] == "FROM"
    assert del_res["steps"][1]["clause"] == "WHERE"
    assert del_res["steps"][2]["clause"] == "DELETE"
    assert del_res["final_row_count"] == 7

    upd_res = simulate_query_pipeline("UPDATE emp SET salary = 99000 WHERE emp_id = 101;")
    assert upd_res["steps"][-1]["clause"] == "UPDATE"
    updated_row = next(r for r in upd_res["steps"][-1]["rows"] if r["emp_id"] == 101)
    assert updated_row["salary"] == 99000

    ins_res = simulate_query_pipeline("INSERT INTO emp (emp_id, emp_name, dept, salary) VALUES (109, 'Nithin', 'ENGINEERING', 85000);")
    assert ins_res["steps"][-1]["clause"] == "INSERT"
    assert ins_res["final_row_count"] == 9
    assert "BEFORE" in ins_res["input_datasets_ascii"]
    assert "AFTER INSERT" in ins_res["input_datasets_ascii"]
    assert "AFTER DELETE" in del_res["input_datasets_ascii"]
    assert "AFTER UPDATE" in upd_res["input_datasets_ascii"]


def test_join_clauses_inner_left_right():
    """INNER, LEFT, and RIGHT JOINs between emp and dept should match and pad NULLs accurately."""
    inner = simulate_query_pipeline("SELECT e.emp_name, d.location FROM emp e INNER JOIN dept d ON e.dept = d.dept;")
    assert [s["clause"] for s in inner["steps"]] == ["FROM", "JOIN", "SELECT"]
    assert inner["final_row_count"] == 7  # Devendra Jha (HR) is unmatched

    left = simulate_query_pipeline("SELECT e.emp_name, d.location FROM emp e LEFT JOIN dept d ON e.dept = d.dept;")
    assert left["final_row_count"] == 8
    hr_row = next(r for r in left["steps"][-1]["rows"] if r["e.emp_name"] == "Devendra Jha")
    assert hr_row["d.location"] == "NULL"

    right = simulate_query_pipeline("SELECT e.emp_name, d.dept FROM emp e RIGHT JOIN dept d ON e.dept = d.dept;")
    assert right["final_row_count"] == 8  # 7 matched emp rows + 1 FINANCE row with NULL emp_name
    fin_row = next(r for r in right["steps"][-1]["rows"] if r["d.dept"] == "FINANCE")
    assert fin_row["e.emp_name"] == "NULL"


def test_custom_table_synthesizes_ephemeral_dataset():
    """Queries targeting custom tables should ephemerally synthesize a matching dataset."""
    sql = "SELECT id, name, email FROM users WHERE name LIKE 'A%' ORDER BY created_at DESC LIMIT 10;"
    res = simulate_query_pipeline(sql)
    assert res["steps"][0]["clause"] == "FROM"
    assert res["steps"][0]["input_count"] == 8
    assert res["final_row_count"] > 0
    final_rows = res["steps"][-1]["rows"]
    assert all(r["name"].lower().startswith("a") for r in final_rows)
    assert all("@example.com" in r["email"] for r in final_rows)


def test_unknown_emp_column_raises_helpful_error():
    """Querying non-existent columns on canonical 'emp' should raise a clear ValueError."""
    with pytest.raises(ValueError) as exc_col:
        simulate_query_pipeline("SELECT id, name FROM emp;")
    assert "Unknown column" in str(exc_col.value)


def test_like_operator_filters_correctly():
    """WHERE with LIKE pattern should filter matching rows accurately."""
    res = simulate_query_pipeline("SELECT emp_name FROM emp WHERE emp_name LIKE 'A%';")
    names = [r["emp_name"] for r in res["steps"][-1]["rows"]]
    assert names == ["Aditi Rao", "Ananya Patel"]

