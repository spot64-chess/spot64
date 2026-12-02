from __future__ import annotations

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from spot64.coach.models import CoachStudentLink


def create_player(client: TestClient, player_id: str, name: str | None = None) -> dict[str, str]:
    response = client.post("/v1/players", json={"id": player_id, "display_name": name})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_share_then_stop_sharing_removes_access(client: TestClient) -> None:
    coach = create_player(client, "coach", "Coach")
    student = create_player(client, "student")
    shared_coaches = "/v1/players/student/coaches"
    student_link = "/v1/coaches/coach/students/student"
    dashboard = "/v1/coaches/coach/dashboard"

    assert client.get(shared_coaches, headers=student).json() == {
        "player_id": "student",
        "coaches": [],
    }
    created = client.post(student_link, headers=student)
    assert created.status_code == 201
    linked_at = created.json()["created_at"]
    listed = client.get(shared_coaches, headers=student)
    assert listed.status_code == 200
    assert listed.json() == {
        "player_id": "student",
        "coaches": [{"coach_id": "coach", "display_name": "Coach", "linked_at": linked_at}],
    }
    assert client.get(dashboard, headers=coach).json()["students"][0]["student_id"] == "student"
    assert client.get(student_link, headers=coach).status_code == 200

    deleted = client.delete(student_link, headers=student)
    assert deleted.status_code == 204
    assert deleted.content == b""
    assert client.get(shared_coaches, headers=student).json()["coaches"] == []
    assert client.get(dashboard, headers=coach).json()["students"] == []
    revoked_detail = client.get(student_link, headers=coach)
    assert revoked_detail.status_code == 404
    assert revoked_detail.json() == {"detail": "This player does not share with you"}

    absent = client.delete(student_link, headers=student)
    assert absent.status_code == 404
    assert absent.json() == {"detail": "You do not share with this coach"}


def test_list_uses_link_time_then_coach_id_and_includes_names(
    client: TestClient, db_session: Session
) -> None:
    student = create_player(client, "student")
    other_student = create_player(client, "other-student")
    early = datetime(2025, 1, 1, tzinfo=UTC)
    later = datetime(2025, 2, 1, tzinfo=UTC)
    for coach_id, name, when in (
        ("coach-1", "Last link", later),
        ("coach-4", None, early),
        ("coach-3", "Named coach", early),
    ):
        create_player(client, coach_id, name)
        assert (
            client.post(f"/v1/coaches/{coach_id}/students/student", headers=student).status_code
            == 201
        )
        link = db_session.get(CoachStudentLink, (coach_id, "student"))
        assert link is not None
        link.created_at = when
    db_session.commit()
    create_player(client, "other-coach", "Not shared")
    assert (
        client.post(
            "/v1/coaches/other-coach/students/other-student", headers=other_student
        ).status_code
        == 201
    )

    listed = client.get("/v1/players/student/coaches", headers=student)

    assert listed.status_code == 200
    assert listed.json()["player_id"] == "student"
    coaches = listed.json()["coaches"]
    assert [(coach["coach_id"], coach["display_name"]) for coach in coaches] == [
        ("coach-3", "Named coach"),
        ("coach-4", None),
        ("coach-1", "Last link"),
    ]
    assert [
        datetime.fromisoformat(coach["linked_at"]).replace(tzinfo=UTC) for coach in coaches
    ] == [
        early,
        early,
        later,
    ]


def test_share_errors_use_player_facing_messages(client: TestClient) -> None:
    student = create_player(client, "student")
    create_player(client, "coach")
    missing = client.post("/v1/coaches/unknown/students/student", headers=student)
    assert missing.status_code == 404
    assert missing.json() == {"detail": "No player has this coach code"}
    self_share = client.post("/v1/coaches/student/students/student", headers=student)
    assert self_share.status_code == 422
    assert self_share.json() == {"detail": "You cannot share with yourself"}
    student_link = "/v1/coaches/coach/students/student"
    assert client.post(student_link, headers=student).status_code == 201
    duplicate = client.post(student_link, headers=student)
    assert duplicate.status_code == 409
    assert duplicate.json() == {"detail": "You already share with this coach"}


def test_only_student_can_stop_sharing_or_list_their_coaches(client: TestClient) -> None:
    coach = create_player(client, "coach")
    student = create_player(client, "student")
    other_student = create_player(client, "other-student")
    student_link = "/v1/coaches/coach/students/student"
    assert client.post(student_link, headers=student).status_code == 201
    for headers in (coach, other_student):
        assert client.delete(student_link, headers=headers).status_code == 403
        assert client.get("/v1/players/student/coaches", headers=headers).status_code == 403
    assert client.get(student_link, headers=coach).status_code == 200
    for headers in (student, other_student):
        assert client.get(student_link, headers=headers).status_code == 403
        assert client.get("/v1/coaches/coach/dashboard", headers=headers).status_code == 403


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("POST", "/v1/coaches/coach/students/student"),
        ("DELETE", "/v1/coaches/coach/students/student"),
        ("GET", "/v1/players/student/coaches"),
        ("GET", "/v1/coaches/coach/dashboard"),
        ("GET", "/v1/coaches/coach/students/student"),
    ],
)
def test_coach_endpoints_require_authentication(client: TestClient, method: str, path: str) -> None:
    create_player(client, "coach")
    create_player(client, "student")
    assert client.request(method, path).status_code == 401
