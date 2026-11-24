module probe;
  logic clk = 0;
  always #5 clk = ~clk;
  int v;
  covergroup cg;
    cp: coverpoint v { bins lo = {[0:3]}; bins hi = {[4:7]}; bins never = {100}; }
  endgroup
  class knob;
    rand int gap;
    int maxg = 5;
    constraint c { gap inside {[0:maxg]}; gap dist {0 := 3, [1:maxg] := 1}; }
  endclass
  cover property (@(posedge clk) v == 2 ##1 v == 3);
  cg g = new;
  initial begin
    knob k = new;
    for (int i = 0; i < 8; i++) begin
      @(posedge clk); v = i; g.sample();
      if (!k.randomize()) $display("randomize failed");
      $display("gap=%0d", k.gap);
    end
    $display("coverage=%0.1f", g.get_coverage());
    $finish;
  end
endmodule
