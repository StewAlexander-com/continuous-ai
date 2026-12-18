<!-- release-title: v2.15.13: Keep file paths separate from read requests -->
Conversational file requests such as `just read :read ~/notes.md` now keep the
filename separate from the question, even when the file is missing. Aida can
report the actual missing path instead of treating the whole request as a filename.

The fix quotes both arguments when building an internal read command. Directory
listings and explicit `:read` commands keep their existing behavior. Regression
tests cover repeated paths, spaces, apostrophes and Windows-style paths.
