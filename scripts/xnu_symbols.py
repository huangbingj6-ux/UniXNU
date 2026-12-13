"""Symbol names of the XNU kernel of a build tree, for the archives that must not collide with it."""
import subprocess
from pathlib import Path

OBJ = 'build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837'


def defined_names(paths, global_only):
    """Defined symbol names of Mach-O files and archives."""
    names = set()
    paths = [str(path) for path in paths]
    for start in range(0, len(paths), 200):
        command = ['xcrun', 'nm', *(['-g'] if global_only else []), '-U', '-j', *paths[start:start + 200]]
        names |= {line.strip() for line in subprocess.check_output(command, text=True).splitlines() if line.startswith('_')}
    return names


def kernel_names(root, global_only=True):
    """Names of the XNU kernel alone: the recorded checkpoint kernel if present, else the objects of this tree's XNU link
    (link.filelist, written by every kernel pass before it links). A kernel linked with the archives of this tree would
    contain their own names, so it is not used."""
    root = Path(root)
    checkpoint = root / 'build/xnu/checkpoints/native-4k-user-abi/kernel.macho'
    if checkpoint.is_file():
        return defined_names([checkpoint], global_only)
    filelist = root / OBJ / 'link.filelist'
    if filelist.is_file():
        # A pass whose compile failed leaves its filelist naming objects it did not produce; the next pass rebuilds them and its
        # link sees them, so only the objects that exist are read here.
        objects = [line.strip() for line in filelist.read_text().splitlines() if line.strip()]
        candidates = [path for path in objects if Path(path).is_file()]
    else:
        # A first-tree bootstrap pass compiles every object but can stop at its link (which is expected and tolerated by
        # kernel.py) before the top-level link.filelist is written.  The per-component LDFILELIST files and the .o files
        # are already present, so derive the same name set directly from the compiled objects.  Only the defined global
        # names matter here (they are what a namespaced archive must not collide with), so this is equivalent.
        objroot = root / OBJ
        if not objroot.is_dir():
            raise SystemExit('No XNU symbol names: run a kernel pass first (it writes link.filelist)')
        candidates = sorted(path for path in objroot.rglob('*.o') if path.is_file())
        if not candidates:
            raise SystemExit('No XNU symbol names: run a kernel pass first (it writes link.filelist)')
    names = defined_names(candidates, global_only)
    # The link also exports aliases (all-alias.exp: "_real _alias") that no object defines under that name.
    aliases = root / OBJ / 'all-alias.exp'
    if aliases.is_file():
        names |= {word for line in aliases.read_text().splitlines() for word in line.split() if word.startswith('_')}
    # The kernel's public symbol set is not only what object files define: XNU's
    # config/*.exports files list symbols the kernel exports to kexts and to the
    # static kernel ABI, including symbols whose definitions live in libraries or
    # are synthesized by the linker (e.g. __os_log_default / __os_log_internal in
    # Libkern.exports, _kfree_type_impl and the mach_vm_* / vm_fault entries in
    # Private.exports). A component may legally import any of these. Object-only
    # scanning misses them and yields false "unavailable kernel import" failures,
    # so fold the full export table in. Each line is a bare name or "real:alias";
    # both sides are kernel-visible names.
    config = root / '.cache/xnu-work/config'
    if config.is_dir():
        for export in config.glob('*.exports'):
            for line in export.read_text(errors='replace').splitlines():
                line = line.strip()
                if not line or line.startswith('#'):
                    continue
                for word in line.split(':'):
                    word = word.strip()
                    if word.startswith('_'):
                        names.add(word)
    return names
