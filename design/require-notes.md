# Daniel's notes on requirements

A reference on names for headline attributes:
https://orgmode.org/manual/Special-Properties.html

The module should read/write these header-adjacent attributes:

- TODO keyword: TODO WAIT HOLD | DEAD DONE or a list from the file
- priority: [#A] [#B] [#C] or none (none sorts as [#B])
- Headline text (ITEM)
- Planning timestamps https://orgmode.org/manual/Deadlines-and-Scheduling.html
  - CLOSED: timestamp when the item was marked DONE (or DEAD)
  - DEADLINE: timestamp when it should be done
  - SCHEDULED: timestamp when work should start
- CUSTOM_ID: (unique in file) may be derived once from header text, or
  sequential. Stored in PROPERTIES drawer below headline and planning
  line, if any.
- timestamp: <date time> of an item https://orgmode.org/manual/Timestamps.html

list_tags() returns the tag list actually used by all the file's headers,
or from a line like:

#+TAGS: quick urgent import

https://orgmode.org/manual/Setting-Tags.html

list_todos() returns the default todo states (TODO | DONE) or custom
states from a line like:

#+TODO: TODO WAIT HOLD | DEAD DONE

https://orgmode.org/manual/Per_002dfile-keywords.html
