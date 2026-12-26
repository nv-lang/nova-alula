# The contract of the answers of the operations of the party `process` of the stand (0.36)
#
# The contract is data of the host that binds the implementation of the service; the machine says nothing about it.
# One rule on a line: the party, the field of the request that carries the operation and the case of the variant
# (field.operation), an arrow, the forms of the result that answer this operation. The operation is the variant of
# the field `call` of the request (the record ProcessRequest); a result names a form of the variant ProcessResult
# on the wire.
#
# The executor that hands the answers to the engine under this contract (alula.answer_contract: Engine.guarded_arrival
# instead of on_arrival) does not give the machine an answer of another operation: such an answer is a refusal of the
# form FormNotFixed on the existing path. Without the contract the former path stands; the tests x-mismatched-variant
# and x-operation-mismatch of the stand inject the event directly, bypassing the executor.
#
# A line that is empty or starts with `#` is a comment.

process call.RunIt -> Completed, NotStarted
process call.QueryIt -> State
