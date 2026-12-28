# GitLab service contract

This machine requests the status of pipeline 123 in project 42. The registry declares the operation and result types. The host can bind the same contract to an HTTP, process, native, or test implementation.

Check the machine from the repository root with the 0.37 CLI.

```sh
./target/alula check examples/gitlab/pipeline.alula.md --registry examples/gitlab/registry.md
```
