# ABOUTME: Lets python -m idevice_configurator run the command-line tool.
# ABOUTME: The installed idevice-configurator script calls the same main function.
import sys

from idevice_configurator.cli import main

sys.exit(main())
