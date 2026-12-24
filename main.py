import argparse

import config


def main():
    parser = argparse.ArgumentParser(description="Wegram WeChat admin")
    parser.add_argument(
        "--env-file",
        default="",
        help="path to .env file (default: .env, or ENV_FILE)",
    )
    args, _unknown = parser.parse_known_args()
    if args.env_file:
        config.set_env_file(args.env_file)

    from admin.accounts import all_accounts, bind, ensure_ready, reset
    from admin.maintenance import run_startup_maintenance
    from utils import caichengyu
    import wechat_syncer

    ensure_ready()
    run_startup_maintenance()
    for acc in all_accounts():
        token = bind(acc.id)
        try:
            caichengyu.init(config.runtime_path("chat_images"))
        finally:
            reset(token)
    wechat_syncer.start()


if __name__ == "__main__":
    main()
