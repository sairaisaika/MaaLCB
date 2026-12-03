"""Start the game over, once, for a task that begins at the main screen and is not there.

The dailies start from the main screen, Drive or the Luxcavation list. Until 2026-12-02
a daily that found any other page did one of two things: with a Mirror run open in the
ledger it did nothing and passed ("left for the Mirror run"), otherwise it failed. Both
leave a hosted list short: on a day the Mirror schedule has no run, nothing ever finishes
that run, so the module exchange, the EXP stage and the Thread stage were skipped again
at every start, for as long as the game stood inside the dungeon.

The game keeps a Mirror run on its server: after a start the main screen comes up and
Drive offers the run again (live 2026-12-01 20:32, a list that began with the game
closed did its dailies and then resumed the run to its payout). So the way out of a
page a daily does not know is the one "close game" and "open game" already use: stop
the app, start it, wait out the title screen. It is used once per task, and only by a
task that has not pressed anything yet.
"""
from . import device_tasks
from .game_launch import open_game


def restart(controller, directory, journal, task, *, close=device_tasks.close_game, start=open_game):
    """Stop the game and start it again; True when it is in the foreground again."""
    journal.record('game_restart_intent', task=task)
    try:
        closed = close(controller, journal)
        if not closed.get('passed'):
            journal.record('game_restart_stopped', task=task, step='close', reason=closed.get('reason'),
                           input_sent=True)
            return False
        opened = start(controller, directory, journal)
    except (ValueError, OSError, RuntimeError, TimeoutError) as error:
        journal.record('game_restart_stopped', task=task, step='error', error=str(error)[:160], input_sent=True)
        return False
    passed = bool(opened.get('passed'))
    journal.record('game_restarted' if passed else 'game_restart_stopped', task=task, step='open',
                   reason=opened.get('reason'), input_sent=True)
    return passed
