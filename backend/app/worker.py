from time import sleep

from app.runtime import get_runtime


def main():
    runtime = get_runtime()
    try:
        with runtime.worker_lock():
            runtime.processing.recover()
            while True:
                if not runtime.processing.process_next():
                    sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        runtime.close()


if __name__ == "__main__":
    main()
