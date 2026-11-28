module \$_DFF_NN0_ (input D, C, R, output Q);
  wire cn, rp;
  \$_NOT_ i0 (.A(C), .Y(cn));
  \$_NOT_ i1 (.A(R), .Y(rp));
  \$_DFF_PP0_ f (.D(D), .C(cn), .R(rp), .Q(Q));
endmodule
module \$_DFF_PN0_ (input D, C, R, output Q);
  wire rp;
  \$_NOT_ i1 (.A(R), .Y(rp));
  \$_DFF_PP0_ f (.D(D), .C(C), .R(rp), .Q(Q));
endmodule
