"""Launch the graphical workspace or execute a review command."""

import sys

if len(sys.argv) == 1:
    from .desktop import main

    main()
else:
    from .workspace.commands import main

    sys.exit(main(sys.argv[1:]))
