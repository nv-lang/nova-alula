"""Machine format emitted by the release CLI, independent of package version."""


def machine_version(package):
    return '0.38' if package.startswith(('0.39.', '0.40.')) else package.rsplit('.', 1)[0]
