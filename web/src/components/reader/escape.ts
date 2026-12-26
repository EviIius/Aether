/** Presses of Escape that are for the file on a phone's screen, not to close it: there it ends what's
 * being done. They're stopped before the file gets them, as those are that closed a menu. */
export const forFile = new WeakSet<Event>();
