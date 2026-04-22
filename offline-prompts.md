# Offline Prompts

This is a mailbox for prompts from Daniel to Claude that were written
between sessions.

## Use the same conventions for notes and body

`get_heading` returns `notes` and `body`, both str.

`notes` is all the notes lines, joined by "\n".
All `notes` lines are complete as found. Not truncated.

I think that `body` should use the same convention: return lines
as-found, joined by "\n", until the total length is >=
`body_limit`. Not truncated. This will result in `len(body)` usually
exceeding `body_limit` by 1/2 the average line length but that's ok.

As its possible for the notes to grow long too, `body_limit` should be
renamed `text_limit` and applied to `notes` also, the same way as
`body`.

-- Daniel Birket
