"""Manage logins (run on the server, from the prototype folder).

    python3 -m app.users add NAME [--admin] [--limit 30]   # prints a new password
    python3 -m app.users reset NAME                        # new password, same settings
    python3 -m app.users remove NAME
    python3 -m app.users list
"""
import argparse

from . import store


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("cmd", choices=["add", "reset", "remove", "list"])
    ap.add_argument("name", nargs="?")
    ap.add_argument("--admin", action="store_true")
    ap.add_argument("--limit", type=int, default=30, help="videos per month (AI cost cap)")
    a = ap.parse_args()
    if a.cmd == "list":
        for n, u in store.users().items():
            print(f"{n:<20} {'admin' if u['admin'] else 'client':<7} limit {u['monthly_limit']}/month"
                  f"  used {store.videos_this_month(n)}")
        return
    if not a.name:
        ap.error("NAME is required")
    if a.cmd == "remove":
        store.remove_user(a.name)
        print(f"removed {a.name}")
        return
    old = store.users().get(a.name, {})
    pw = store.add_user(a.name, admin=a.admin or old.get("admin", False),
                        monthly_limit=a.limit if a.cmd == "add" else old.get("monthly_limit", a.limit))
    print(f"{a.name}: password {pw}   (give it to this person only)")


if __name__ == "__main__":
    main()
