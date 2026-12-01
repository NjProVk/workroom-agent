"""Unit tests for mid-run user steering."""
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from agent_sim.core.run_control import apply_user_steering, format_user_steering


class TestFormatUserSteering:
    def test_marks_correction_not_new_turn(self):
        text = format_user_steering(["use the other file"])
        assert "NOT a new user turn" in text
        assert "use the other file" in text
        assert "Acknowledge briefly" not in text

    def test_forbids_immediate_final_answer(self):
        text = format_user_steering(["stop, do Y instead"])
        assert "Do NOT produce a final answer" in text
        assert "CONTINUE the original task" in text


class TestApplyUserSteering:
    def test_injects_tool_result_not_human_message(self):
        msgs = [HumanMessage(content="original task")]
        out = apply_user_steering(msgs, format_user_steering(["fix the path"]))
        assert not any(isinstance(m, HumanMessage) and "fix the path" in str(m.content) for m in out[1:])
        assert isinstance(out[-1], ToolMessage)
        assert out[-1].name == "user_steering"
        assert isinstance(out[-2], AIMessage)
        assert out[-2].tool_calls[0]["name"] == "user_steering"
        assert "NOT a new user turn" in str(out[-1].content)

    def test_closes_pending_tool_calls(self):
        msgs = [
            HumanMessage(content="task"),
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "call_read",
                        "name": "read_file",
                        "args": {"path": "a.py"},
                        "type": "tool_call",
                    }
                ],
            ),
        ]
        out = apply_user_steering(msgs, format_user_steering(["also check b.py"]))
        interrupt = [
            m for m in out if isinstance(m, ToolMessage) and m.tool_call_id == "call_read"
        ]
        assert len(interrupt) == 1
        assert "Interrupted" in interrupt[0].content
        assert out[-1].name == "user_steering"

    def test_moves_partial_draft_into_tool_body(self):
        msgs = [
            HumanMessage(content="task"),
            AIMessage(content="Here is the final answer..."),
        ]
        out = apply_user_steering(
            msgs,
            format_user_steering(["no, keep going"]),
            partial_content="Here is the final answer...",
        )
        assert not any(
            isinstance(m, AIMessage) and "final answer" in str(getattr(m, "content", ""))
            for m in out
        )
        assert "Interrupted assistant draft" in str(out[-1].content)
        assert "Here is the final answer..." in str(out[-1].content)
