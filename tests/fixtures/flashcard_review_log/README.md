# Synthetic flashcard review log

`review-log.json` is a review log from a widely used flashcard app in the shape `POST /v1/players/{player_id}/training-record/foreign-review-log` takes: rows of the log's nine whole-number fields. It was written by hand for the tests and comes from no real collection or person.

Its eight rows cover every review type (learning, review, relearning, filtered, manual and rescheduled), an answer of each button, rows with no answer, an interval in seconds and in days, a factor written as an ease and one written as an encoded difficulty, and an answer time at the source's cap. `docs/training-record.md` maps each field.
