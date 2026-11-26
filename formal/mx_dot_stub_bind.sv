// Formal-only bind of mx_dot8_props onto mx_dot_stub. Not compiled by simulation.
// stub_bmc_lat2 leaves STUB_LAT3 unset and passes -G S0=0: LAT 2, capacity 3 (mx_dot ARCH=1).
// stub_bmc_lat3 defines STUB_LAT3 and passes -G S0=1: LAT 3, capacity 4 (mx_dot8).
`ifdef STUB_LAT3
bind mx_dot_stub mx_dot8_props #(.LAT(3), .CAPACITY(4)) u_props (.*);
`else
bind mx_dot_stub mx_dot8_props #(.LAT(2), .CAPACITY(3)) u_props (.*);
`endif
