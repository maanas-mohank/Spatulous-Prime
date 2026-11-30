"""Start the robot: python -m robot.main"""

import logging

import uvicorn

from robot import config


def main():
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    uvicorn.run("robot.web.server:app", host=config.HOST, port=config.PORT, log_level="info")


if __name__ == "__main__":
    main()
