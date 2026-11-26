"""Recurring auto-productions (e.g. a 7 PM bulletin every day built from an RSS feed)."""
import time
import traceback

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from . import agent, db, runner

_sched = BackgroundScheduler()  # uses the local machine time zone


def _job_id(sid):
    return f"sched-{sid}"


def run_schedule(sid):
    s = db.get_schedule(sid)
    if not s:
        return None
    brief = dict(s["brief"])
    if s.get("rss_url"):
        brief["rss_url"] = s["rss_url"]
    brief["auto_approve"] = bool(s.get("auto_approve"))
    brief["title"] = brief.get("title") or s["name"]
    if brief.get("agentic"):
        # Agent desk schedule: the AI producer reads the feed, writes, reviews and renders on its own.
        goal = brief.get("agent_goal") or f"Produce today's {brief['title']}."
        if brief.get("rss_url"):
            goal += f" Use the latest items from this feed: {brief.pop('rss_url')}"
        pid = db.create_production(brief, schedule_id=sid)
        db.update_schedule(sid, last_run=time.time())
        try:
            agent.start_run(goal, brief, auto_render=True, pid=pid)
        except Exception as e:
            db.update_production(pid, status="failed", message=f"Scheduled agent failed: {e}"[:500])
        return pid
    pid = db.create_production(brief, schedule_id=sid)
    db.update_schedule(sid, last_run=time.time())
    try:
        runner.write_script(pid)
        runner.enqueue(pid)
    except Exception as e:
        traceback.print_exc()
        db.update_production(pid, status="failed", message=f"Scheduled script failed: {e}"[:500])
    return pid


def sync():
    """(Re)register every enabled schedule with APScheduler."""
    for job in _sched.get_jobs():
        job.remove()
    for s in db.list_schedules():
        if s["enabled"]:
            _sched.add_job(run_schedule, CronTrigger(day_of_week=s["days"], hour=s["hour"], minute=s["minute"]),
                           args=[s["id"]], id=_job_id(s["id"]), replace_existing=True, misfire_grace_time=600)


def next_runs():
    return {j.id.replace("sched-", ""): (j.next_run_time.isoformat() if j.next_run_time else None) for j in _sched.get_jobs()}


def start():
    if not _sched.running:
        _sched.start()
    sync()
