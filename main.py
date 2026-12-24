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

    from admin.maintenance import run_startup_maintenance
    from utils import caichengyu
    import wechat_syncer

    run_startup_maintenance()
    caichengyu.init(config.runtime_path("chat_images"))
    wechat_syncer.start()


if __name__ == "__main__":
    main()
