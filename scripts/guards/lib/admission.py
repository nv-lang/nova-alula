"""The eight pinned inputs of the Admission corpus, shared by the guard and release check."""

from hashlib import sha256

DIRECTORY = 'examples/admission'
CORPUS = '2967b25f189e54254eefbbba89f85d974f15360e'
# Keep the source pin independent of a local git history. The two 0.37 sources lift the version header of the pinned 0.36 corpus.
DIGESTS = {
    'choose.alula.md': 'f058a03b4bbd939137dc08637b2a447c0fde188f8d53f23f9f7cb7cff61515b8',
    'empty-available.alula.test.json': 'd47e91235548bdc289416f4f18c172ec8d66b134f1738206a67eaf135767b8e5',
    'empty-full.alula.test.json': '8fc2bc4cb546de881668104502d427151a2134be2db18456bc1ae6e35ae0c6a1',
    'flags.alula.md': '91a70bd51356fd8cbc4f61e6c0d9836b9c4469465f34069b346340090b6f9f5c',
    'missing-capacity.alula.test.json': 'b87525fd43f5efdc44569cc6375eabf79b59e67900c2285b35bbced998e5a9fa',
    'mixed-observations.alula.test.json': '9b78fc44aa0140109b4f16252d9d8ded45444c6bf18ecb701dac71a1ad7bb1ac',
    'waiting-available.alula.test.json': '0386469d8d5b80ac5c8bfc71479bae45af6f285dbfaca4b870fda7d64a9b9461',
    'waiting-full.alula.test.json': '34627f141506ca75ea61263f1b48659a593843d8992e76890b9a4766b99be88c',
}


def is_input(name):
    # The native runner can prefer a compiled tree over its Markdown source.
    return name.lower().endswith(('.alula.md', '.alula.txt', '.alula.json', '.alula.test.json'))


def read_folder(folder):
    # Include untracked files that would be visible to the native test runner.
    return {p.relative_to(folder).as_posix(): p.read_bytes()
            for p in folder.rglob('*') if p.is_file() and is_input(p.name)}


# The corpus of 0.35 (the commit 674e907 of this repository) for the cross-environment run with the CLI of 0.35.3
# and Alula.js: the same six tests and the two sources with the header 0.35.
CORPUS_035 = '674e907c3923e6b4d1fd387d31b3cd33d48ca5dc'
DIGESTS_035 = dict(DIGESTS, **{
    'choose.alula.md': '3be2ad45a1052868d8e447654939a51eed54809e0ecffc04b0f4aea9fc3f8462',
    'flags.alula.md': '456ca637d5795d0b0088fbaa448481526c33bcc0696f9fedef4a1f317a25216b',
})


def check_inputs(files, digests=None):
    """Yield all discrepancies, including a deleted corpus and shadow trees."""
    digests = DIGESTS if digests is None else digests
    for name in sorted(digests.keys() | files.keys()):
        data = files.get(name)
        if name not in digests:
            yield name, 'unexpected test or machine'
        elif data is None:
            yield name, 'missing input'
        elif sha256(data.replace(b'\r\n', b'\n')).hexdigest() != digests[name]:
            yield name, f'differs from Admission {CORPUS[:10] if digests is DIGESTS else CORPUS_035[:10]}'
