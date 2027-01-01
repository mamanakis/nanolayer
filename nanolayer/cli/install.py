import json
import logging
from typing import Dict, List, Optional, TypedDict

import typer

from nanolayer.installers.apk.apk_installer import ApkInstaller
from nanolayer.installers.apt.apt_installer import AptInstaller
from nanolayer.installers.apt_get.apt_get_installer import AptGetInstaller
from nanolayer.installers.aptitude.aptitude_installer import AptitudeInstaller
from nanolayer.installers.devcontainer_feature.oci_feature_installer import (
    OCIFeatureInstaller,
)
from nanolayer.installers.dnf.dnf_installer import DnfInstaller
from nanolayer.installers.gh_release.gh_release_installer import GHReleaseInstaller
from nanolayer.installers.pacman.pacman_installer import PacmanInstaller
from nanolayer.installers.pkg.pkg_installer import PkgInstaller
from nanolayer.installers.zypper.zypper_installer import ZypperInstaller

logger = logging.getLogger(__name__)

app = typer.Typer(pretty_exceptions_show_locals=False, pretty_exceptions_short=False)


def _validate_args(value: Optional[List[str]]) -> Optional[List[str]]:
    if value is not None:
        for arg in value:
            splitted_arg = arg.split("=")
            if len(splitted_arg) < 2 or len(splitted_arg[0]) == 0:
                raise typer.BadParameter("Must be formatted as 'key=value'")
    return value


@app.command("devcontainer-feature")
def install_devcontainer_feature(
    feature: str,
    option: Optional[List[str]] = typer.Option(None, callback=_validate_args),
    remote_user: Optional[str] = typer.Option(None),
    env: Optional[List[str]] = typer.Option(None, callback=_validate_args),
    verbose: bool = False,
    invoke_entrypoint: bool = False,
) -> None:
    def _key_val_arg_to_dict(args: Optional[List[str]]) -> Dict[str, str]:
        if args is None:
            return {}

        args_dict = {}
        for single_arg in args:
            single_arg = _strip_if_wrapped_around(single_arg, '"')
            arg_name = single_arg.split("=")[0]
            arg_value = single_arg[len(arg_name) + 1 :]
            arg_value = _strip_if_wrapped_around(arg_value, '"')
            args_dict[arg_name] = arg_value
        return args_dict

    def _strip_if_wrapped_around(value: str, char: str) -> str:
        if len(char) > 1:
            raise ValueError(
                "For clarity sake, will only strip one character at a time"
            )

        if len(value) >= 2 and value[0] == char and value[-1] == char:
            return value.strip(char)
        return value

    options_dict = _key_val_arg_to_dict(option)
    envs_dict = _key_val_arg_to_dict(env)

    OCIFeatureInstaller.install(
        feature_ref=feature,
        envs=envs_dict,
        options=options_dict,
        remote_user=remote_user,
        verbose=verbose,
        invoke_entrypoint=invoke_entrypoint,
    )


class _EphemeralKwargs(TypedDict, total=False):
    ephemeral: list[str]


def _ephemeral_kwarg(ephemeral: Optional[str]) -> _EphemeralKwargs:
    if not ephemeral:
        return {}
    return {"ephemeral": ephemeral.split(",")}


@app.command("pkg")
def install_pkg_packages(
    packages: str = typer.Argument(
        None,
        help="comma separated list of packages (supports pkgA|pkgB fallbacks)",
    ),
    clean_cache: bool = True,
    ephemeral: Optional[str] = typer.Option(
        None,
        help="comma separated list of temporary packages to purge during cleanup",
    ),
) -> None:
    PkgInstaller.install(
        packages=packages.split(",") if packages else [],
        clean_cache=clean_cache,
        **_ephemeral_kwarg(ephemeral),
    )


@app.command("apt-get")
def install_apt_get_packages(
    packages: str = typer.Argument(
        None, help="comma separated list of apt-get packages"
    ),
    ppas: Optional[str] = typer.Option(
        None, help="comma separated list of ppas to make use of"
    ),
    force_ppas_on_non_ubuntu: bool = False,
    clean_ppas: bool = True,
    clean_cache: bool = True,
    preserve_apt_list: bool = True,
    ephemeral: Optional[str] = typer.Option(
        None,
        help="comma separated list of temporary packages to purge during cleanup",
    ),
) -> None:
    AptGetInstaller.install(
        packages=packages.split(",") if packages else [],
        ppas=ppas.split(",") if ppas else None,
        force_ppas_on_non_ubuntu=force_ppas_on_non_ubuntu,
        clean_ppas=clean_ppas,
        clean_cache=clean_cache,
        preserve_apt_list=preserve_apt_list,
        **_ephemeral_kwarg(ephemeral),
    )


@app.command("apt")
def install_apt_packages(
    packages: str = typer.Argument(None, help="comma separated list of apt packages"),
    ppas: Optional[str] = typer.Option(
        None, help="comma separated list of ppas to make use of"
    ),
    force_ppas_on_non_ubuntu: bool = False,
    clean_ppas: bool = True,
    clean_cache: bool = True,
    preserve_apt_list: bool = True,
    ephemeral: Optional[str] = typer.Option(
        None,
        help="comma separated list of temporary packages to purge during cleanup",
    ),
) -> None:
    AptInstaller.install(
        packages=packages.split(",") if packages else [],
        ppas=ppas.split(",") if ppas else None,
        force_ppas_on_non_ubuntu=force_ppas_on_non_ubuntu,
        clean_ppas=clean_ppas,
        clean_cache=clean_cache,
        preserve_apt_list=preserve_apt_list,
        **_ephemeral_kwarg(ephemeral),
    )


@app.command("aptitude")
def install_aptitude_packages(
    packages: str = typer.Argument(
        None, help="comma separated list of aptitude packages"
    ),
    ppas: Optional[str] = typer.Option(
        None, help="comma separated list of ppas to make use of"
    ),
    force_ppas_on_non_ubuntu: bool = False,
    clean_ppas: bool = True,
    clean_cache: bool = True,
    preserve_apt_list: bool = True,
    ephemeral: Optional[str] = typer.Option(
        None,
        help="comma separated list of temporary packages to purge during cleanup",
    ),
) -> None:
    AptitudeInstaller.install(
        packages=packages.split(",") if packages else [],
        ppas=ppas.split(",") if ppas else None,
        force_ppas_on_non_ubuntu=force_ppas_on_non_ubuntu,
        clean_ppas=clean_ppas,
        clean_cache=clean_cache,
        preserve_apt_list=preserve_apt_list,
        **_ephemeral_kwarg(ephemeral),
    )


@app.command("apk")
def install_apk_packages(
    packages: str = typer.Argument(None, help="comma separated list of apk packages"),
    preserve_apk_cache: bool = True,
    ephemeral: Optional[str] = typer.Option(
        None,
        help="comma separated list of temporary packages to purge during cleanup",
    ),
) -> None:
    ApkInstaller.install(
        packages=packages.split(",") if packages else [],
        preserve_apk_cache=preserve_apk_cache,
        **_ephemeral_kwarg(ephemeral),
    )


@app.command("dnf")
def install_dnf_packages(
    packages: str = typer.Argument(None, help="comma separated list of dnf packages"),
    clean_cache: bool = True,
    ephemeral: Optional[str] = typer.Option(
        None,
        help="comma separated list of temporary packages to purge during cleanup",
    ),
) -> None:
    DnfInstaller.install(
        packages=packages.split(",") if packages else [],
        clean_cache=clean_cache,
        **_ephemeral_kwarg(ephemeral),
    )


@app.command("pacman")
def install_pacman_packages(
    packages: str = typer.Argument(
        None, help="comma separated list of pacman packages"
    ),
    clean_cache: bool = True,
    preserve_sync_db: bool = True,
    ephemeral: Optional[str] = typer.Option(
        None,
        help="comma separated list of temporary packages to purge during cleanup",
    ),
) -> None:
    PacmanInstaller.install(
        packages=packages.split(",") if packages else [],
        clean_cache=clean_cache,
        preserve_sync_db=preserve_sync_db,
        **_ephemeral_kwarg(ephemeral),
    )


@app.command("zypper")
def install_zypper_packages(
    packages: str = typer.Argument(
        None, help="comma separated list of zypper packages"
    ),
    clean_cache: bool = True,
    ephemeral: Optional[str] = typer.Option(
        None,
        help="comma separated list of temporary packages to purge during cleanup",
    ),
) -> None:
    ZypperInstaller.install(
        packages=packages.split(",") if packages else [],
        clean_cache=clean_cache,
        **_ephemeral_kwarg(ephemeral),
    )


@app.command("gh-release")
def install_gh_release_binary(
    repo: str,
    binary_names: str = typer.Argument(
        None, help="comma separated list of binary names"
    ),
    version: str = "latest",
    lib_name: Optional[str] = None,
    asset_regex: Optional[str] = None,
    bin_location: Optional[str] = None,
    lib_location: Optional[str] = None,
    force: bool = False,
    release_tag_regex: Optional[str] = None,
    filter_assets_by_architecture: bool = True,
    filter_assets_by_platform: bool = True,
    filter_assets_by_misc: bool = True,
    filter_assets_by_bitness: bool = True,
    prerelease: bool = False,
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="Resolve tag and winning asset without root privileges, downloading, or installing",
    ),
    json_output: bool = typer.Option(
        False,
        "--json",
        help="Output dry-run resolution metadata as JSON (requires --dry-run)",
    ),
) -> None:
    if not binary_names:
        raise typer.BadParameter("binary names cannot be empty string")
    if json_output and not dry_run:
        raise typer.BadParameter("--json requires --dry-run")

    parsed_binaries = [
        name.strip() for name in binary_names.split(",") if name.strip()
    ]
    if not parsed_binaries:
        raise typer.BadParameter("binary names cannot be empty string")

    if dry_run:
        resolution = GHReleaseInstaller.resolve(
            repo=repo,
            binary_names=parsed_binaries,
            version=version,
            asset_regex=asset_regex,
            release_tag_regex=release_tag_regex,
            filter_assets_by_architecture=filter_assets_by_architecture,
            filter_assets_by_platform=filter_assets_by_platform,
            filter_assets_by_misc=filter_assets_by_misc,
            filter_assets_by_bitness=filter_assets_by_bitness,
            prerelease=prerelease,
        )
        if json_output:
            typer.echo(json.dumps(resolution.to_dict(), indent=2))
        else:
            typer.echo(
                f"repo: {resolution.repo}\n"
                f"tag: {resolution.tag}\n"
                f"asset: {resolution.asset_name}\n"
                f"url: {resolution.browser_download_url}\n"
                f"digest: {resolution.digest or 'none'}"
            )
        return

    GHReleaseInstaller.install(
        repo=repo,
        binary_names=parsed_binaries,
        lib_name=lib_name,
        bin_location=bin_location,
        lib_location=lib_location,
        version=version,
        asset_regex=asset_regex,
        force=force,
        release_tag_regex=release_tag_regex,
        filter_assets_by_architecture=filter_assets_by_architecture,
        filter_assets_by_platform=filter_assets_by_platform,
        filter_assets_by_misc=filter_assets_by_misc,
        filter_assets_by_bitness=filter_assets_by_bitness,
        prerelease=prerelease,
    )
