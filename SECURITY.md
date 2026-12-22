# Security policy

clean_dump deletes files, so in this project a **safety problem is a security problem**. That includes:

- a rule or guard that can delete data the user would lose (documents, sign-ins, keys, settings, app data),
- following a symlink, junction or mount point out of the folder being cleaned,
- deleting something other than what was shown and confirmed (a path that changed between scan and delete),
- a rule file or path that makes it act outside the user's home folder.

## Reporting

If the details are private or the problem is serious, report it privately through
**Security → Report a vulnerability** on GitHub
(<https://github.com/sun1211/cleanup_everything/security/advisories/new>). Otherwise, the
*Listed something that is not junk* issue form is fine.

Please include the OS, the path (use `~` for your home folder), the rule id (press Enter on the item),
and whether anything was actually deleted. You should get a first answer within a week. Fixes for
data-loss problems are released before anything else.

## Supported versions

Only the latest release on `main` gets fixes.
