# GitLab service contract

This machine requests the status of pipeline 123 in project 42. The registry declares the operation and result types. The host can bind the same contract to an HTTP, process, native, or test implementation.

Check the machine from the repository root with the 0.40 CLI. The standalone registry contains the same service contract as the suite registry in `examples/registry.md`.

```sh
./target/alula check examples/gitlab/pipeline.alula.md --registry examples/gitlab/registry.md
```
